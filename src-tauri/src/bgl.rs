//! Read the airport and SimObject jetway references in supported, local BGLs.
//! Model libraries and other scenery sections do not need to be loaded.
use std::{
    fs::File,
    io::{Read, Seek, SeekFrom},
    path::Path,
};

pub struct Airport {
    pub icao: String,
    pub name: Option<String>,
    pub jetways: Vec<Option<String>>,
}

fn u16_at(bytes: &[u8], offset: usize) -> Option<u16> {
    Some(u16::from_le_bytes(
        bytes.get(offset..offset + 2)?.try_into().ok()?,
    ))
}

fn u32_at(bytes: &[u8], offset: usize) -> Option<usize> {
    Some(u32::from_le_bytes(bytes.get(offset..offset + 4)?.try_into().ok()?) as usize)
}

fn read_at(file: &mut File, length: u64, offset: usize, size: usize) -> Option<Vec<u8>> {
    const LIMIT: usize = 32 * 1024 * 1024;
    if size > LIMIT || offset.checked_add(size)? as u64 > length {
        return None;
    }
    let mut bytes = vec![0; size];
    file.seek(SeekFrom::Start(offset as u64)).ok()?;
    file.read_exact(&mut bytes).ok()?;
    Some(bytes)
}

fn icao(record: &[u8], offset: usize, shift: u32) -> Option<String> {
    const CHARACTERS: &[u8] = b"  0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
    let mut value = u32_at(record, offset)? >> shift;
    let mut chars = Vec::new();
    while value != 0 {
        chars.push(CHARACTERS[value % 38]);
        value /= 38;
    }
    if !(3..=6).contains(&chars.len()) || !chars.iter().all(u8::is_ascii_alphanumeric) {
        return None;
    }
    chars.reverse();
    String::from_utf8(chars).ok()
}

fn take_record<'a>(data: &mut &'a [u8]) -> Option<(u16, &'a [u8])> {
    let kind = u16_at(data, 0)?;
    let length = u32_at(data, 2)?;
    if length < 6 || length > data.len() {
        return None;
    }
    let (record, rest) = data.split_at(length);
    *data = rest;
    Some((kind, record))
}

fn string(bytes: &[u8]) -> Option<String> {
    let part = bytes.split(|&b| b == 0).next()?;
    let name = std::str::from_utf8(part).ok()?.trim();
    (!name.is_empty() && !name.chars().any(char::is_control)).then(|| name.to_owned())
}

fn jetway_title(record: &[u8]) -> Option<String> {
    // The first scenery object is the bridge. A second object can be the
    // terminal link and must never be treated as an alternate bridge.
    let first_size = u16_at(record, 14)? as usize;
    let object = record.get(18..18 + first_size)?;
    if u16_at(object, 2)? as usize != first_size {
        return None;
    }
    let name_offset = match u16_at(object, 0)? {
        0x19 => 52,
        0x1d => 54,       // MSFS 2024 SimObject has two extra bytes before its title.
        _ => return None, // Library GUID or another object type.
    };
    let name_size = u32_at(object, 48)?;
    if !(2..=512).contains(&name_size) {
        return None;
    }
    string(object.get(name_offset..name_offset + name_size)?)
}

fn airport(kind: u16, record: &[u8]) -> Option<Airport> {
    let (header_size, icao_offset, icao_shift) = match kind {
        0x3c => (56, 40, 5),  // Legacy airport with library-based jetways.
        0x56 => (68, 40, 5),  // MSFS 2020 airport.
        0x113 => (92, 76, 6), // MSFS 2024 airport.
        _ => return None,
    };
    let mut children = record.get(header_size..)?;
    let mut airport = Airport {
        icao: icao(record, icao_offset, icao_shift)?,
        name: None,
        jetways: Vec::new(),
    };
    while !children.is_empty() {
        let (kind, contents) = take_record(&mut children)?;
        match kind {
            0x19 => airport.name = string(&contents[6..]),
            0xde => airport.jetways.push(jetway_title(contents)),
            0x3a => airport.jetways.push(None),
            _ => {}
        }
    }
    Some(airport)
}

pub fn airports(path: &Path) -> Option<Vec<Airport>> {
    let mut file = File::open(path).ok()?;
    let length = file.metadata().ok()?.len();
    let header = read_at(&mut file, length, 0, 56)?;
    if u32_at(&header, 0)? != 0x1992_0201 || u32_at(&header, 4)? != 56 {
        return None;
    }
    let section_count = u32_at(&header, 20)?;
    if section_count > 1024 {
        return None;
    }
    let sections = read_at(&mut file, length, 56, section_count * 20)?;
    let mut airports = Vec::new();
    for section in sections
        .chunks_exact(20)
        .filter(|part| u32_at(part, 0) == Some(3))
    {
        let count = u32_at(section, 8)?;
        let table_size = u32_at(section, 16)?;
        let stride = match table_size.checked_div(count) {
            Some(16 | 20) if table_size % count == 0 => table_size / count,
            _ => continue,
        };
        let table = read_at(&mut file, length, u32_at(section, 12)?, table_size)?;
        for row in table.chunks_exact(stride) {
            let offset = u32_at(row, stride - 8)?;
            let size = u32_at(row, stride - 4)?;
            let data = read_at(&mut file, length, offset, size)?;
            let mut records = data.as_slice();
            for _ in 0..u32_at(row, stride - 12)? {
                let (kind, record) = take_record(&mut records)?;
                if let Some(airport) = airport(kind, record) {
                    airports.push(airport);
                }
            }
        }
    }
    Some(airports)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keeps_legacy_library_jetways_unresolved() {
        let mut record = vec![0; 56];
        record[40..44].copy_from_slice(&0x03f5_07a1u32.to_le_bytes());
        record.extend(b"\x3a\x00\x06\x00\x00\x00");

        let parsed = airport(0x3c, &record).unwrap();
        assert_eq!(parsed.icao, "ZSQZ");
        assert_eq!(parsed.jetways, vec![None]);
    }

    #[test]
    fn reads_only_the_first_named_simobject_and_rejects_truncation() {
        let title = b"Shared_Jetway";
        let mut object = vec![0; 52];
        object[0..2].copy_from_slice(&0x19u16.to_le_bytes());
        let size = (object.len() + title.len()) as u16;
        object[2..4].copy_from_slice(&size.to_le_bytes());
        object[48..52].copy_from_slice(&(title.len() as u32).to_le_bytes());
        object.extend(title);

        let mut bridge = vec![0; 18];
        bridge[14..16].copy_from_slice(&size.to_le_bytes());
        let record_size = bridge.len() + object.len();
        bridge[..2].copy_from_slice(&0xdeu16.to_le_bytes());
        bridge[2..6].copy_from_slice(&(record_size as u32).to_le_bytes());
        bridge.extend(object);
        assert_eq!(jetway_title(&bridge).as_deref(), Some("Shared_Jetway"));
        assert_eq!(jetway_title(&bridge[..bridge.len() - 1]), None);

        let mut record = vec![0; 68];
        record[40..44].copy_from_slice(&0x03f5_07a1u32.to_le_bytes());
        record.extend(bridge);
        let parsed = airport(0x56, &record).unwrap();
        assert_eq!(parsed.icao, "ZSQZ");
        assert_eq!(parsed.jetways, vec![Some("Shared_Jetway".into())]);
    }

    #[test]
    fn reads_msfs_2024_airport_and_keeps_each_placement_of_a_shared_model() {
        let title = b"ZGSZ_JETWAY";
        let mut object = vec![0; 54];
        object[..2].copy_from_slice(&0x1du16.to_le_bytes());
        let size = (object.len() + title.len() + 3) as u16;
        object[2..4].copy_from_slice(&size.to_le_bytes());
        object[48..52].copy_from_slice(&(title.len() as u32).to_le_bytes());
        object.extend(title);
        object.extend([0; 3]);

        let mut bridge = vec![0; 18];
        bridge[..2].copy_from_slice(&0xdeu16.to_le_bytes());
        bridge[2..6].copy_from_slice(&u32::from(size + 18).to_le_bytes());
        bridge[6..8].copy_from_slice(&529u16.to_le_bytes());
        bridge[8..10].copy_from_slice(&10u16.to_le_bytes());
        bridge[10..12].copy_from_slice(&12u16.to_le_bytes());
        bridge[14..16].copy_from_slice(&size.to_le_bytes());
        bridge.extend(object);

        let mut record = vec![0; 92];
        record[76..80].copy_from_slice(&0x07d9_3641u32.to_le_bytes());
        record.extend(b"\x19\x00\x0c\x00\x00\x00Baoan\0");
        record.extend(&bridge);
        bridge[10..12].copy_from_slice(&23u16.to_le_bytes());
        record.extend(bridge);

        let parsed = airport(0x113, &record).unwrap();
        assert_eq!(parsed.icao, "ZGSZ");
        assert_eq!(parsed.name.as_deref(), Some("Baoan"));
        assert_eq!(parsed.jetways, vec![Some("ZGSZ_JETWAY".into()); 2]);
    }
}
