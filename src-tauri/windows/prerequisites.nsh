!include "WordFunc.nsh"
!define UAP_PREREQUISITES_DIR "${__FILEDIR__}\.prerequisites"
!include "${UAP_PREREQUISITES_DIR}\vc-version.nsh"

!macro UAP_INSTALL_RUNTIME filename name
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File "${UAP_PREREQUISITES_DIR}\${filename}"
  SetOutPath "$INSTDIR"
  StrCpy $R1 ""
  IfSilent 0 +2
  StrCpy $R1 " /quiet"
  DetailPrint "Installing ${name}"
  ClearErrors
  ExecWait '"$PLUGINSDIR\${filename}" /install /norestart$R1' $R2
  ${If} ${Errors}
    DetailPrint "${name} setup did not complete."
  ${ElseIf} $R2 == 3010
    SetRebootFlag true
  ${ElseIf} $R2 != 0
    DetailPrint "${name} setup returned $R2."
  ${EndIf}
  Delete "$PLUGINSDIR\${filename}"
  ClearErrors
!macroend

!macro NSIS_HOOK_POSTINSTALL
  Push $R0
  Push $R1
  Push $R2
  Push $R3

  ; Package Tool links to the 64-bit Visual C++ v14 runtime.
  SetRegView 64
  ReadRegStr $R0 HKLM "SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64" "Version"
  SetRegView lastused
  ${If} $R0 != ""
    StrCpy $R0 $R0 "" 1  ; The registry value starts with 'v'.
    ${VersionCompare} $R0 "${UAP_VC_RUNTIME_VERSION}" $R2
    StrCmp $R2 2 0 uap_detect_dotnet
  ${EndIf}
  !insertmacro UAP_INSTALL_RUNTIME "vc_redist.x64.exe" "Microsoft Visual C++ Redistributable (x64)"
  uap_detect_dotnet:
  ; The SDK Core installer requires the x64 desktop runtime, 8.0.2 or newer.
  StrCpy $R3 "$PROGRAMFILES64\dotnet\shared\Microsoft.WindowsDesktop.App"
  ClearErrors
  FindFirst $R0 $R1 "$R3\8.0.*"
  IfErrors uap_install_dotnet
  uap_check_dotnet:
    StrCpy $R2 $R1 "" 4
    IntCmp $R2 2 0 uap_next_dotnet 0
    IfFileExists "$R3\$R1\System.Windows.Forms.dll" uap_close_dotnet_search
  uap_next_dotnet:
    ClearErrors
    FindNext $R0 $R1
    IfErrors 0 uap_check_dotnet
    FindClose $R0
  uap_install_dotnet:
    !insertmacro UAP_INSTALL_RUNTIME "windowsdesktop-runtime-win-x64.exe" "Microsoft .NET 8 Desktop Runtime (x64)"
    Goto uap_dotnet_done
  uap_close_dotnet_search:
    FindClose $R0
  uap_dotnet_done:
    Pop $R3
    Pop $R2
    Pop $R1
    Pop $R0
!macroend
