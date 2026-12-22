//! '항상 맨 위에 두기' 끄기(12-22 피드백 #80) — 보조 모니터에서 브라우저 등이 카드 위로 올 수 있게.
//! 켜져 있으면(기본) 창 설정(alwaysOnTop) 그대로고 여기서는 아무것도 돌지 않는다.
//! 끄면 보통 창처럼 두되, 게임이 앞에 있고 카드가 게임과 같은 모니터에 있을 때만 맨 위로 올린다 —
//! 안 그러면 테두리 없는 창 모드 게임이 카드를 덮어 조회해도 안 보인다.
//! tao 의 set_always_on_top 은 창을 활성화할 수 있어(apply_click_through 설명 참고) SetWindowPos 를 직접 쓴다.
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use tauri::Manager;

/// true = 항상 맨 위(기본)
static ALWAYS: AtomicBool = AtomicBool::new(true);
static WATCHING: AtomicBool = AtomicBool::new(false);
static ORDER: Mutex<()> = Mutex::new(()); // 감시 스레드와 raise 가 순서를 섞지 않게

/// 앞 창에 따라 지금 맨 위에 있어야 하나. None = 지금 그대로(우리 창이 앞이면 건드리지 않는다)
fn want_topmost(fg: &str, same_monitor: bool) -> Option<bool> {
    match fg {
        "overlay" => None,
        "game" => Some(same_monitor),
        _ => Some(false),
    }
}

#[cfg(windows)]
mod win {
    #[link(name = "user32")]
    extern "system" {
        pub fn GetForegroundWindow() -> isize;
        pub fn GetWindowLongPtrW(hwnd: isize, index: i32) -> isize;
        pub fn SetWindowPos(hwnd: isize, after: isize, x: i32, y: i32, cx: i32, cy: i32, flags: u32) -> i32;
        pub fn MonitorFromWindow(hwnd: isize, flags: u32) -> isize;
        pub fn GetClassNameW(hwnd: isize, name: *mut u16, max: i32) -> i32;
    }
    const TOPMOST: isize = -1;
    const NOTOPMOST: isize = -2;
    // SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_NOOWNERZORDER
    const FLAGS: u32 = 0x0001 | 0x0002 | 0x0010 | 0x0200;

    pub fn is_topmost(hwnd: isize) -> bool {
        unsafe { GetWindowLongPtrW(hwnd, -20) & 0x0000_0008 != 0 } // GWL_EXSTYLE · WS_EX_TOPMOST
    }
    pub fn same_monitor(a: isize, b: isize) -> bool {
        unsafe { MonitorFromWindow(a, 2) == MonitorFromWindow(b, 2) } // MONITOR_DEFAULTTONEAREST
    }
    pub fn up(hwnd: isize) {
        unsafe { SetWindowPos(hwnd, TOPMOST, 0, 0, 0, 0, FLAGS) };
    }
    pub fn down(hwnd: isize) {
        unsafe { SetWindowPos(hwnd, NOTOPMOST, 0, 0, 0, 0, FLAGS) };
    }
    /// 맨 위를 풀면 Windows 는 보통 창들 가운데 맨 앞에 둔다 → 방금 누른 창을 덮지 않게 그 바로 뒤로.
    /// 바탕 화면·작업 표시줄 뒤로 보내면 아예 안 보이므로 그때는 풀기만 한다.
    pub fn down_behind(hwnd: isize, fg: isize) {
        down(hwnd);
        if fg == 0 || is_topmost(fg) {
            return;
        }
        let mut buf = [0u16; 32];
        let n = unsafe { GetClassNameW(fg, buf.as_mut_ptr(), buf.len() as i32) };
        let class = String::from_utf16_lossy(&buf[..n.max(0) as usize]);
        if matches!(class.as_str(), "Progman" | "WorkerW" | "Shell_TrayWnd" | "Shell_SecondaryTrayWnd") {
            return;
        }
        unsafe { SetWindowPos(hwnd, fg, 0, 0, 0, 0, FLAGS) };
    }
}

#[cfg(windows)]
fn main_hwnd(app: &tauri::AppHandle) -> Option<isize> {
    app.get_webview_window("main")?.hwnd().ok().map(|h| h.0 as isize)
}

/// 앞 창을 0.25초마다 보고 맨 위 여부를 맞춘다. 설정을 다시 켜면 스스로 끝난다.
#[cfg(windows)]
fn watch(hwnd: isize) {
    std::thread::spawn(move || {
        let mut last = (0isize, String::new()); // 앞 창이 그대로면 프로세스를 다시 묻지 않는다
        while !ALWAYS.load(Ordering::SeqCst) {
            let fg = unsafe { win::GetForegroundWindow() };
            if fg != last.0 {
                last = (fg, crate::get_foreground_kind());
            }
            if let Some(want) = want_topmost(&last.1, win::same_monitor(hwnd, fg)) {
                let _g = ORDER.lock();
                if !ALWAYS.load(Ordering::SeqCst) && want != win::is_topmost(hwnd) {
                    if want {
                        win::up(hwnd)
                    } else {
                        win::down_behind(hwnd, fg)
                    }
                }
            }
            std::thread::sleep(std::time::Duration::from_millis(250));
        }
        WATCHING.store(false, Ordering::SeqCst);
        // 끝나는 사이에 다시 껐으면 이어서 본다
        if !ALWAYS.load(Ordering::SeqCst) && !WATCHING.swap(true, Ordering::SeqCst) {
            watch(hwnd);
        }
    });
}

#[tauri::command]
pub fn set_always_top(app: tauri::AppHandle, on: bool) {
    #[cfg(windows)]
    {
        let Some(hwnd) = main_hwnd(&app) else { return };
        ALWAYS.store(on, Ordering::SeqCst);
        if on {
            let _g = ORDER.lock();
            if !win::is_topmost(hwnd) {
                win::up(hwnd);
            }
        } else if !WATCHING.swap(true, Ordering::SeqCst) {
            watch(hwnd);
        }
    }
    #[cfg(not(windows))]
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.set_always_on_top(on);
    }
}

/// 시세를 조회하거나 카드를 다시 띄웠을 때 — 다른 창에 가려져 있으면 포커스 없이 앞으로 한 번 꺼낸다.
#[tauri::command]
pub fn raise_overlay(app: tauri::AppHandle) {
    #[cfg(windows)]
    if !ALWAYS.load(Ordering::SeqCst) {
        if let Some(hwnd) = main_hwnd(&app) {
            let _g = ORDER.lock();
            if !win::is_topmost(hwnd) {
                win::up(hwnd);
                win::down(hwnd);
            }
        }
    }
    #[cfg(not(windows))]
    let _ = app;
}

#[cfg(test)]
mod tests {
    use super::want_topmost;

    #[test]
    fn topmost_only_over_the_game_on_the_same_monitor() {
        assert_eq!(want_topmost("game", true), Some(true));
        assert_eq!(want_topmost("game", false), Some(false));
        assert_eq!(want_topmost("other", true), Some(false));
        assert_eq!(want_topmost("none", true), Some(false));
        assert_eq!(want_topmost("overlay", true), None);
    }
}
