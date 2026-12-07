//! Windows keyboard-focus & clipboard bridge for FL Studio and other VST3/CLAP hosts.
//!
//! Why this exists:
//! 1. `baseview`'s Win32 backend does not call `SetFocus(hwnd)` on click and does not respond to
//!    `WM_GETDLGCODE`, so FL Studio keeps Win32 focus on its parent wrapper and steals letters
//!    (Typing Keyboard to Piano), Spacebar (play/stop), and `Ctrl+V`!
//! 2. FL Studio's Delphi message pump automatically yields keyboard input whenever `GetFocus()`
//!    points to a native Win32 `"EDIT"` control returning `DLGC_WANTALLKEYS | DLGC_WANTCHARS`.
//!
//! This module locates our `Baseview-*` HWND, attaches a clean 1x1 offscreen `"EDIT"` child proxy
//! while any egui `TextEdit` has focus, forwards characters & navigation keys cleanly to `baseview`,
//! handles `Ctrl+V` / `Ctrl+C` natively via Win32 clipboard, and hands focus back to FL Studio
//! the instant text editing ends so DAW shortcuts resume immediately.

use crate::state::SharedState;
use std::sync::Arc;

#[cfg(windows)]
pub struct WinFocusBridge {
    baseview_hwnd: Option<isize>,
    edit_proxy_hwnd: Option<isize>,
    was_wanting_keyboard: bool,
    was_ctrl_v_down: bool,
    state: Arc<SharedState>,
}

#[cfg(not(windows))]
pub struct WinFocusBridge;

impl WinFocusBridge {
    pub fn new(state: Arc<SharedState>) -> Self {
        #[cfg(windows)]
        {
            Self {
                baseview_hwnd: None,
                edit_proxy_hwnd: None,
                was_wanting_keyboard: false,
                was_ctrl_v_down: false,
                state,
            }
        }
        #[cfg(not(windows))]
        {
            let _ = state;
            Self
        }
    }

    /// Call once per egui frame from `editor::update`.
    pub fn sync_frame(&mut self, wants_keyboard: bool, pointer_clicked_inside: bool) {
        #[cfg(windows)]
        unsafe {
            self.sync_frame_win(wants_keyboard, pointer_clicked_inside);
        }
        #[cfg(not(windows))]
        {
            let _ = (wants_keyboard, pointer_clicked_inside);
        }
    }
}

#[cfg(windows)]
mod win_impl {
    use super::WinFocusBridge;
    use crate::drag_drop;
    use crate::state::SharedState;
    use std::ffi::OsStr;
    use std::os::windows::ffi::OsStrExt;
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::Arc;
    use windows::core::PCWSTR;
    use windows::Win32::Foundation::{BOOL, HWND, LPARAM, LRESULT, POINT, WPARAM};
    use windows::Win32::System::Threading::GetCurrentProcessId;
    use windows::Win32::UI::Shell::{
        DefSubclassProc, RemoveWindowSubclass, SetWindowSubclass,
    };
    use windows::Win32::UI::Input::KeyboardAndMouse::{
        GetAsyncKeyState, GetFocus, GetKeyState, SetFocus, VK_A, VK_BACK, VK_C, VK_CONTROL,
        VK_DELETE, VK_DOWN, VK_END, VK_ESCAPE, VK_HOME, VK_LCONTROL, VK_LEFT, VK_LSHIFT, VK_MENU,
        VK_RCONTROL, VK_RETURN, VK_RIGHT, VK_RSHIFT, VK_SHIFT, VK_TAB, VK_UP, VK_V, VK_X,
    };
    use windows::Win32::UI::WindowsAndMessaging::{
        CreateWindowExW, DestroyWindow, EnumChildWindows, GetClassNameW, GetCursorPos,
        GetForegroundWindow, GetParent, GetWindowThreadProcessId, IsWindow, SendMessageW,
        WindowFromPoint, DLGC_HASSETSEL, DLGC_WANTALLKEYS, DLGC_WANTARROWS, DLGC_WANTCHARS,
        DLGC_WANTTAB, ES_AUTOHSCROLL, WINDOW_EX_STYLE, WM_CHAR, WM_GETDLGCODE, WM_KEYDOWN,
        WM_KEYUP, WM_LBUTTONDOWN, WM_NCDESTROY, WM_PASTE, WS_CHILD, WS_VISIBLE,
    };

    const BASEVIEW_SUBCLASS_ID: usize = 0x4C4B_5431;
    const EDIT_PROXY_SUBCLASS_ID: usize = 0x4C4B_5432;

    struct SubclassCtx {
        baseview_hwnd: isize,
        wants_keyboard: Arc<AtomicBool>,
        shared: Arc<SharedState>,
    }

    fn is_baseview_window(hwnd: HWND, our_pid: u32) -> bool {
        unsafe {
            if hwnd.0.is_null() || !IsWindow(hwnd).as_bool() {
                return false;
            }
            let mut pid = 0u32;
            GetWindowThreadProcessId(hwnd, Some(&mut pid));
            if pid != our_pid {
                return false;
            }
            let mut buf = [0u16; 64];
            let len = GetClassNameW(hwnd, &mut buf) as usize;
            if len == 0 {
                return false;
            }
            let name = String::from_utf16_lossy(&buf[..len]);
            name.starts_with("Baseview-")
        }
    }

    struct EnumFindData {
        our_pid: u32,
        found: Option<isize>,
    }

    unsafe extern "system" fn enum_find_baseview(hwnd: HWND, lparam: LPARAM) -> BOOL {
        let data = &mut *(lparam.0 as *mut EnumFindData);
        if is_baseview_window(hwnd, data.our_pid) {
            data.found = Some(hwnd.0 as isize);
            return BOOL(0);
        }
        BOOL(1)
    }

    fn locate_baseview_hwnd() -> Option<isize> {
        unsafe {
            let our_pid = GetCurrentProcessId();
            // 1. Fast path: window directly under the mouse cursor
            let mut pt = POINT::default();
            if GetCursorPos(&mut pt).is_ok() {
                let mut cur = WindowFromPoint(pt);
                for _ in 0..4 {
                    if is_baseview_window(cur, our_pid) {
                        return Some(cur.0 as isize);
                    }
                    let Ok(parent) = GetParent(cur) else {
                        break;
                    };
                    if parent.0.is_null() || parent == cur {
                        break;
                    }
                    cur = parent;
                }
            }
            // 2. Fallback: search children of the active foreground DAW window
            let fg = GetForegroundWindow();
            if !fg.0.is_null() {
                let mut data = EnumFindData {
                    our_pid,
                    found: None,
                };
                let _ = EnumChildWindows(
                    fg,
                    Some(enum_find_baseview),
                    LPARAM(&mut data as *mut EnumFindData as isize),
                );
                if data.found.is_some() {
                    return data.found;
                }
            }
            None
        }
    }

    fn is_forwarded_control_vk(vk: u16) -> bool {
        matches!(
            vk,
            v if v == VK_BACK.0
                || v == VK_DELETE.0
                || v == VK_LEFT.0
                || v == VK_RIGHT.0
                || v == VK_UP.0
                || v == VK_DOWN.0
                || v == VK_HOME.0
                || v == VK_END.0
                || v == VK_RETURN.0
                || v == VK_ESCAPE.0
                || v == VK_TAB.0
                || v == VK_SHIFT.0
                || v == VK_LSHIFT.0
                || v == VK_RSHIFT.0
                || v == VK_CONTROL.0
                || v == VK_LCONTROL.0
                || v == VK_RCONTROL.0
                || v == VK_MENU.0
        )
    }

    unsafe extern "system" fn baseview_subclass_proc(
        hwnd: HWND,
        msg: u32,
        wparam: WPARAM,
        lparam: LPARAM,
        uid: usize,
        ref_data: usize,
    ) -> LRESULT {
        let ctx = ref_data as *mut SubclassCtx;
        if msg == WM_NCDESTROY {
            let _ = RemoveWindowSubclass(hwnd, Some(baseview_subclass_proc), uid);
            if !ctx.is_null() {
                drop(Box::from_raw(ctx));
            }
            return DefSubclassProc(hwnd, msg, wparam, lparam);
        }
        if !ctx.is_null() {
            let c = &*ctx;
            match msg {
                WM_LBUTTONDOWN => {
                    if !c.wants_keyboard.load(Ordering::Acquire) {
                        let _ = SetFocus(hwnd);
                    }
                }
                WM_GETDLGCODE => {
                    if c.wants_keyboard.load(Ordering::Acquire) {
                        return LRESULT(
                            (DLGC_WANTALLKEYS
                                | DLGC_WANTCHARS
                                | DLGC_WANTARROWS
                                | DLGC_WANTTAB
                                | DLGC_HASSETSEL) as isize,
                        );
                    }
                }
                WM_KEYDOWN => {
                    if c.wants_keyboard.load(Ordering::Acquire) {
                        let ctrl = (GetKeyState(VK_CONTROL.0 as i32) as u16 & 0x8000) != 0;
                        if ctrl && wparam.0 as u16 == VK_V.0 {
                            if let Some(clip) = drag_drop::read_clipboard_text() {
                                *c.shared.pending_paste.lock() = Some(clip);
                            }
                            return LRESULT(0);
                        }
                        if ctrl && wparam.0 as u16 == VK_C.0 {
                            c.shared.pending_copy_request.store(true, Ordering::Release);
                        }
                    }
                }
                _ => {}
            }
        }
        DefSubclassProc(hwnd, msg, wparam, lparam)
    }

    unsafe extern "system" fn edit_proxy_subclass_proc(
        hwnd: HWND,
        msg: u32,
        wparam: WPARAM,
        lparam: LPARAM,
        uid: usize,
        ref_data: usize,
    ) -> LRESULT {
        let ctx = ref_data as *mut SubclassCtx;
        if msg == WM_NCDESTROY {
            let _ = RemoveWindowSubclass(hwnd, Some(edit_proxy_subclass_proc), uid);
            if !ctx.is_null() {
                drop(Box::from_raw(ctx));
            }
            return DefSubclassProc(hwnd, msg, wparam, lparam);
        }
        if !ctx.is_null() {
            let c = &*ctx;
            let bv = HWND(c.baseview_hwnd as *mut core::ffi::c_void);
            match msg {
                WM_GETDLGCODE => {
                    return LRESULT(
                        (DLGC_WANTALLKEYS
                            | DLGC_WANTCHARS
                            | DLGC_WANTARROWS
                            | DLGC_WANTTAB
                            | DLGC_HASSETSEL) as isize,
                    );
                }
                WM_PASTE => {
                    if let Some(clip) = drag_drop::read_clipboard_text() {
                        *c.shared.pending_paste.lock() = Some(clip);
                    }
                    return LRESULT(0);
                }
                WM_KEYDOWN => {
                    let vk = wparam.0 as u16;
                    let ctrl = (GetKeyState(VK_CONTROL.0 as i32) as u16 & 0x8000) != 0;
                    if ctrl && vk == VK_V.0 {
                        if let Some(clip) = drag_drop::read_clipboard_text() {
                            *c.shared.pending_paste.lock() = Some(clip);
                        }
                        return LRESULT(0);
                    }
                    if ctrl && vk == VK_C.0 {
                        c.shared.pending_copy_request.store(true, Ordering::Release);
                        if IsWindow(bv).as_bool() {
                            let _ = SendMessageW(bv, WM_KEYDOWN, WPARAM(VK_CONTROL.0 as usize), LPARAM(0x001D_0001));
                            let _ = SendMessageW(bv, WM_KEYDOWN, wparam, lparam);
                        }
                        return LRESULT(0);
                    }
                    if ctrl && (vk == VK_A.0 || vk == VK_X.0) {
                        if IsWindow(bv).as_bool() {
                            let _ = SendMessageW(bv, WM_KEYDOWN, WPARAM(VK_CONTROL.0 as usize), LPARAM(0x001D_0001));
                            let _ = SendMessageW(bv, WM_KEYDOWN, wparam, lparam);
                        }
                        return LRESULT(0);
                    }
                    if is_forwarded_control_vk(vk) && IsWindow(bv).as_bool() {
                        let _ = SendMessageW(bv, WM_KEYDOWN, wparam, lparam);
                        return LRESULT(0);
                    }
                    // Returning 0 swallows the EDIT control's internal handling while letting
                    // TranslateMessage's already-queued WM_CHAR arrive next for printable chars.
                    return LRESULT(0);
                }
                WM_CHAR => {
                    // Forward every printable Unicode character (including Space and Turkish glyphs)
                    // cleanly to baseview so egui::Event::Text receives it with zero duplication.
                    if wparam.0 >= 0x20 && IsWindow(bv).as_bool() {
                        let _ = SendMessageW(bv, WM_CHAR, wparam, lparam);
                    }
                    return LRESULT(0);
                }
                WM_KEYUP => {
                    let vk = wparam.0 as u16;
                    if (is_forwarded_control_vk(vk) || vk == VK_A.0 || vk == VK_C.0 || vk == VK_X.0)
                        && IsWindow(bv).as_bool()
                    {
                        let _ = SendMessageW(bv, WM_KEYUP, wparam, lparam);
                    }
                    return LRESULT(0);
                }
                _ => {}
            }
        }
        DefSubclassProc(hwnd, msg, wparam, lparam)
    }

    // Per-process flag shared with the active baseview subclass
    static ACTIVE_WANTS_KEYBOARD: std::sync::OnceLock<Arc<AtomicBool>> =
        std::sync::OnceLock::new();

    fn shared_wants_flag() -> Arc<AtomicBool> {
        ACTIVE_WANTS_KEYBOARD
            .get_or_init(|| Arc::new(AtomicBool::new(false)))
            .clone()
    }

    impl WinFocusBridge {
        pub(super) unsafe fn sync_frame_win(
            &mut self,
            wants_keyboard: bool,
            pointer_clicked_inside: bool,
        ) {
            let wants_flag = shared_wants_flag();
            wants_flag.store(wants_keyboard, Ordering::Release);

            // Validate cached HWND
            if let Some(raw) = self.baseview_hwnd {
                if !IsWindow(HWND(raw as *mut core::ffi::c_void)).as_bool() {
                    self.baseview_hwnd = None;
                    self.edit_proxy_hwnd = None;
                }
            }

            if self.baseview_hwnd.is_none() && (pointer_clicked_inside || wants_keyboard) {
                if let Some(found) = locate_baseview_hwnd() {
                    let bv = HWND(found as *mut core::ffi::c_void);
                    let bv_ctx = Box::new(SubclassCtx {
                        baseview_hwnd: found,
                        wants_keyboard: wants_flag.clone(),
                        shared: self.state.clone(),
                    });
                    let bv_ptr = Box::into_raw(bv_ctx);
                    if !SetWindowSubclass(
                        bv,
                        Some(baseview_subclass_proc),
                        BASEVIEW_SUBCLASS_ID,
                        bv_ptr as usize,
                    )
                    .as_bool()
                    {
                        drop(Box::from_raw(bv_ptr));
                    }

                    // Create tiny offscreen native Win32 "EDIT" child proxy so FL Studio's
                    // Typing-Keyboard-to-Piano & Spacebar yield cleanly while typing!
                    let class_w: Vec<u16> = OsStr::new("EDIT")
                        .encode_wide()
                        .chain(std::iter::once(0))
                        .collect();
                    let empty_w: [u16; 1] = [0];
                    if let Ok(edit_hwnd) = CreateWindowExW(
                        WINDOW_EX_STYLE(0),
                        PCWSTR(class_w.as_ptr()),
                        PCWSTR(empty_w.as_ptr()),
                        WS_CHILD | WS_VISIBLE | windows::Win32::UI::WindowsAndMessaging::WINDOW_STYLE(ES_AUTOHSCROLL as u32),
                        -32,
                        -32,
                        8,
                        8,
                        bv,
                        None,
                        None,
                        None,
                    ) {
                        let ed_ctx = Box::new(SubclassCtx {
                            baseview_hwnd: found,
                            wants_keyboard: wants_flag.clone(),
                            shared: self.state.clone(),
                        });
                        let ed_ptr = Box::into_raw(ed_ctx);
                        if SetWindowSubclass(
                            edit_hwnd,
                            Some(edit_proxy_subclass_proc),
                            EDIT_PROXY_SUBCLASS_ID,
                            ed_ptr as usize,
                        )
                        .as_bool()
                        {
                            self.edit_proxy_hwnd = Some(edit_hwnd.0 as isize);
                        } else {
                            drop(Box::from_raw(ed_ptr));
                            let _ = DestroyWindow(edit_hwnd);
                        }
                    }

                    self.baseview_hwnd = Some(found);
                }
            }

            // Focus transitions: grab native EDIT focus when typing, release back to DAW when done!
            if wants_keyboard {
                if let Some(ed_raw) = self.edit_proxy_hwnd {
                    let ed = HWND(ed_raw as *mut core::ffi::c_void);
                    if IsWindow(ed).as_bool() && GetFocus() != ed {
                        let _ = SetFocus(ed);
                    }
                } else if let Some(bv_raw) = self.baseview_hwnd {
                    let bv = HWND(bv_raw as *mut core::ffi::c_void);
                    if IsWindow(bv).as_bool() && GetFocus() != bv {
                        let _ = SetFocus(bv);
                    }
                }

                // Safety-net Ctrl+V edge detector in case a DAW still swallowed WM_KEYDOWN
                let ctrl_down = (GetAsyncKeyState(VK_CONTROL.0 as i32) as u16 & 0x8000) != 0;
                let v_down = (GetAsyncKeyState(VK_V.0 as i32) as u16 & 0x8000) != 0;
                let both = ctrl_down && v_down;
                if both && !self.was_ctrl_v_down {
                    // Only trigger if our DAW process is in the foreground and subclass didn't already queue paste
                    let fg = GetForegroundWindow();
                    let mut fg_pid = 0u32;
                    if !fg.0.is_null() {
                        GetWindowThreadProcessId(fg, Some(&mut fg_pid));
                    }
                    if fg_pid == GetCurrentProcessId() && self.state.pending_paste.lock().is_none() {
                        if let Some(clip) = drag_drop::read_clipboard_text() {
                            *self.state.pending_paste.lock() = Some(clip);
                        }
                    }
                }
                self.was_ctrl_v_down = both;
            } else {
                self.was_ctrl_v_down = false;
                if self.was_wanting_keyboard {
                    // Return focus cleanly to the DAW wrapper when user finishes typing
                    if let Some(bv_raw) = self.baseview_hwnd {
                        let bv = HWND(bv_raw as *mut core::ffi::c_void);
                        if let Ok(parent) = GetParent(bv) {
                            if !parent.0.is_null() {
                                let _ = SetFocus(parent);
                            }
                        }
                    }
                }
            }

            self.was_wanting_keyboard = wants_keyboard;
        }
    }
}
