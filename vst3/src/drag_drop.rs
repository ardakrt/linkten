use std::path::Path;

/// Read plain UTF-8 text from the OS clipboard (used by Ctrl+V and Paste button).
pub fn read_clipboard_text() -> Option<String> {
    #[cfg(windows)]
    {
        use windows::Win32::Foundation::HGLOBAL;
        use windows::Win32::System::DataExchange::{
            CloseClipboard, GetClipboardData, OpenClipboard,
        };
        use windows::Win32::System::Memory::{GlobalLock, GlobalUnlock};
        use windows::Win32::System::Ole::CF_UNICODETEXT;

        unsafe {
            if OpenClipboard(None).is_err() {
                return None;
            }
            let result = (|| {
                let handle = GetClipboardData(CF_UNICODETEXT.0 as u32).ok()?;
                let hglobal = HGLOBAL(handle.0);
                let ptr = GlobalLock(hglobal) as *const u16;
                if ptr.is_null() {
                    return None;
                }
                let mut len = 0usize;
                while *ptr.add(len) != 0 && len < 4096 {
                    len += 1;
                }
                let slice = std::slice::from_raw_parts(ptr, len);
                let text = String::from_utf16_lossy(slice);
                let _ = GlobalUnlock(hglobal);
                Some(text.trim().to_string())
            })();
            let _ = CloseClipboard();
            result.filter(|s| !s.is_empty())
        }
    }
    #[cfg(not(windows))]
    {
        None
    }
}

/// Write plain UTF-8 text to the OS clipboard (for BPM copy & Ctrl+C).
pub fn write_clipboard_text(text: &str) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::ffi::OsStrExt;
        use windows::Win32::Foundation::{GlobalFree, HANDLE};
        use windows::Win32::System::DataExchange::{
            CloseClipboard, EmptyClipboard, OpenClipboard, SetClipboardData,
        };
        use windows::Win32::System::Memory::{
            GlobalAlloc, GlobalLock, GlobalUnlock, GMEM_MOVEABLE,
        };
        use windows::Win32::System::Ole::CF_UNICODETEXT;

        let wide: Vec<u16> = std::ffi::OsStr::new(text)
            .encode_wide()
            .chain(std::iter::once(0))
            .collect();
        let byte_len = wide.len() * std::mem::size_of::<u16>();

        unsafe {
            if OpenClipboard(None).is_err() {
                return false;
            }
            let ok = (|| {
                if EmptyClipboard().is_err() {
                    return false;
                }
                let Ok(hmem) = GlobalAlloc(GMEM_MOVEABLE, byte_len) else {
                    return false;
                };
                let ptr = GlobalLock(hmem) as *mut u16;
                if ptr.is_null() {
                    let _ = GlobalFree(hmem);
                    return false;
                }
                std::ptr::copy_nonoverlapping(wide.as_ptr(), ptr, wide.len());
                let _ = GlobalUnlock(hmem);
                if SetClipboardData(CF_UNICODETEXT.0 as u32, HANDLE(hmem.0)).is_err() {
                    let _ = GlobalFree(hmem);
                    return false;
                }
                true
            })();
            let _ = CloseClipboard();
            ok
        }
    }
    #[cfg(not(windows))]
    {
        let _ = text;
        false
    }
}

/// Reveal the downloaded sample file (or Samples folder) in Windows Explorer.
pub fn reveal_in_explorer(path: &Path) {
    #[cfg(windows)]
    {
        let mut cmd = std::process::Command::new("explorer.exe");
        if path.is_file() {
            cmd.arg(format!("/select,{}", path.display()));
        } else {
            cmd.arg(path);
        }
        let _ = cmd.spawn();
    }
    #[cfg(not(windows))]
    {
        let _ = path;
    }
}

/// Start a native Windows OLE file drag-and-drop (`IShellItem -> IDataObject`) so the producer
/// can drag a sample directly from Linkten VST3 onto FL Studio's Playlist, Channel Rack,
/// Sampler, Edison, or Slicex — identical to dragging from Windows File Explorer.
pub fn start_native_file_drag(path: &Path) -> Result<(), String> {
    if !path.is_file() {
        return Err("Sample file not found on disk.".to_string());
    }
    #[cfg(windows)]
    {
        win_drag::drag_file(path)
    }
    #[cfg(not(windows))]
    {
        let _ = path;
        Err("Native file drag is currently implemented for Windows hosts.".to_string())
    }
}

#[cfg(windows)]
mod win_drag {
    use std::os::windows::ffi::OsStrExt;
    use std::path::Path;
    use windows::core::{implement, Result as WinResult, HRESULT, PCWSTR};
    use windows::Win32::Foundation::{
        BOOL, DRAGDROP_S_CANCEL, DRAGDROP_S_DROP, DRAGDROP_S_USEDEFAULTCURSORS, S_OK,
    };
    use windows::Win32::System::Com::IDataObject;
    use windows::Win32::System::Ole::{
        DoDragDrop, IDropSource, IDropSource_Impl, OleInitialize, DROPEFFECT, DROPEFFECT_COPY,
    };
    use windows::Win32::System::SystemServices::{MK_LBUTTON, MODIFIERKEYS_FLAGS};
    use windows::Win32::UI::Shell::{BHID_DataObject, IShellItem, SHCreateItemFromParsingName};

    #[implement(IDropSource)]
    struct LinktenDropSource;

    impl IDropSource_Impl for LinktenDropSource_Impl {
        fn QueryContinueDrag(
            &self,
            fescapepressed: BOOL,
            grfkeystate: MODIFIERKEYS_FLAGS,
        ) -> HRESULT {
            if fescapepressed.as_bool() {
                return DRAGDROP_S_CANCEL;
            }
            if (grfkeystate.0 & MK_LBUTTON.0) == 0 {
                return DRAGDROP_S_DROP;
            }
            S_OK
        }

        fn GiveFeedback(&self, _dweffect: DROPEFFECT) -> HRESULT {
            DRAGDROP_S_USEDEFAULTCURSORS
        }
    }

    pub fn drag_file(path: &Path) -> Result<(), String> {
        let abs = std::fs::canonicalize(path).unwrap_or_else(|_| path.to_path_buf());
        // Strip Win32 extended-length prefix `\\?\` because Shell parsing expects normal paths.
        let clean = abs
            .to_string_lossy()
            .strip_prefix(r"\\?\")
            .map(str::to_string)
            .unwrap_or_else(|| abs.to_string_lossy().into_owned());
        let wide: Vec<u16> = std::ffi::OsStr::new(&clean)
            .encode_wide()
            .chain(std::iter::once(0))
            .collect();

        unsafe {
            let _ = OleInitialize(None);
            let shell_item: IShellItem =
                SHCreateItemFromParsingName(PCWSTR(wide.as_ptr()), None)
                    .map_err(|e| format!("Shell item failed: {e}"))?;
            let data_object: IDataObject = shell_item
                .BindToHandler(None, &BHID_DataObject)
                .map_err(|e| format!("DataObject failed: {e}"))?;
            let drop_source: IDropSource = LinktenDropSource.into();
            let mut effect = DROPEFFECT(0);
            let hr = DoDragDrop(&data_object, &drop_source, DROPEFFECT_COPY, &mut effect);
            let _: WinResult<()> = if hr == DRAGDROP_S_DROP || hr == DRAGDROP_S_CANCEL || hr == S_OK
            {
                Ok(())
            } else {
                Err(hr.into())
            };
            Ok(())
        }
    }
}
