use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Duration;

use device_query::{DeviceQuery, DeviceState};
use serde::Serialize;
use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{Emitter, Manager, RunEvent};
use tauri_plugin_global_shortcut::{GlobalShortcutExt, Shortcut, ShortcutState};
use tauri_plugin_notification::NotificationExt;
use tauri_plugin_shell::process::{CommandChild, CommandEvent};

mod topmost;
mod update_cache;
mod build_proof;
mod run_marker;
use tauri_plugin_shell::ShellExt;

#[derive(Serialize, Clone)]
struct CursorPos {
    x: i32,
    y: i32,
    /// 왼쪽 버튼을 지금 누르고 있는가 — 카드를 끄는 도중 클릭 투과 판정이 흔들려 끌기가 끊기지 않게(src/cursorHold.ts)
    left: bool,
}

/// Reveal the main overlay window WITHOUT activating it, so it never steals
/// keyboard/mouse focus from the foreground game. A plain `window.show()` runs
/// ShowWindow(SW_SHOW) which ACTIVATES the window — that's what made ESC/Tab go
/// to the overlay instead of Tarkov after the card auto-hid and a hotkey
/// re-revealed it (reported on 1.1.1/1.1.2). SW_SHOWNOACTIVATE makes it visible
/// (it stays topmost, so it's still above the game) while leaving focus with
/// the game. Clicking the overlay still activates it normally, so settings /
/// correction typing is unaffected. Falls back to a normal show off-Windows or
/// if the HWND can't be obtained.
#[cfg(windows)]
fn reveal_overlay_no_activate(window: &tauri::WebviewWindow) {
    #[link(name = "user32")]
    extern "system" {
        fn ShowWindow(hwnd: isize, n_cmd_show: i32) -> i32;
    }
    const SW_SHOWNOACTIVATE: i32 = 4;
    match window.hwnd() {
        Ok(hwnd) => unsafe {
            ShowWindow(hwnd.0 as isize, SW_SHOWNOACTIVATE);
        },
        Err(_) => {
            let _ = window.show();
        }
    }
    reapply_taskbar(window);
}

#[cfg(not(windows))]
fn reveal_overlay_no_activate(window: &tauri::WebviewWindow) {
    let _ = window.show();
}

/// 클릭 투과(마우스가 오버레이를 지나 게임으로 가게) 켜기/끄기 — 11-06.
/// tao 의 set_ignore_cursor_events 는 창 플래그를 바꿀 때마다 창이 보이면 ShowWindow(SW_SHOW)를 불러 창을 **활성화**한다
/// (tao 0.35.2 window_state.rs apply_diff, SW_SHOWNOACTIVATE 는 생성 직후 한 번뿐). 커서가 카드 위면 마우스 입력이
/// 오버레이로 가서 Windows 가 활성화를 허락하고, 그 순간 게임이 포커스를 잃는다 — 전체 화면은 최소화, 창 모드는 게임이
/// 다시 포커스를 가져가며 오버레이를 덮어 '마우스를 올리면 사라진다'(#55, 11-06 친구 제보·전체 창 모드에서도).
/// → 확장 스타일 비트만 직접 바꾸고 SetWindowPos(SWP_NOACTIVATE) — 활성화 없음. tao 와 같은 비트(TRANSPARENT|LAYERED).
/// tao 는 자기 플래그로 스타일을 다시 계산할 때가 있어(보이기·숨기기 등) 프런트가 주기적으로 다시 맞춘다(바뀔 때만 실제 호출).
#[cfg(windows)]
fn apply_click_through(window: &tauri::WebviewWindow, ignore: bool) -> bool {
    #[link(name = "user32")]
    extern "system" {
        fn GetWindowLongPtrW(hwnd: isize, index: i32) -> isize;
        fn SetWindowLongPtrW(hwnd: isize, index: i32, value: isize) -> isize;
        fn SetWindowPos(hwnd: isize, after: isize, x: i32, y: i32, cx: i32, cy: i32, flags: u32) -> i32;
    }
    const GWL_EXSTYLE: i32 = -20;
    const WS_EX_TRANSPARENT: isize = 0x0000_0020;
    const WS_EX_LAYERED: isize = 0x0008_0000;
    // SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_NOOWNERZORDER
    const SWP_FLAGS: u32 = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020 | 0x0200;
    let Ok(hwnd) = window.hwnd() else {
        let _ = window.set_ignore_cursor_events(ignore);
        return true;
    };
    let hwnd = hwnd.0 as isize;
    unsafe {
        let cur = GetWindowLongPtrW(hwnd, GWL_EXSTYLE);
        let bits = WS_EX_TRANSPARENT | WS_EX_LAYERED;
        let want = if ignore { cur | bits } else { cur & !bits };
        if want == cur {
            return false;
        }
        SetWindowLongPtrW(hwnd, GWL_EXSTYLE, want);
        SetWindowPos(hwnd, 0, 0, 0, 0, 0, SWP_FLAGS);
    }
    true
}

#[cfg(not(windows))]
fn apply_click_through(window: &tauri::WebviewWindow, ignore: bool) -> bool {
    let _ = window.set_ignore_cursor_events(ignore);
    true
}

/// 11-18 커서가 지금 작업 표시줄(보조 모니터·미리보기 창 포함) 위에 있는가. 숨겨진 카드를 작업 표시줄 클릭으로 다시 띄울 때,
/// 다른 창이 닫히면서 Windows 가 오버레이에 포커스를 넘겨 준 경우와 구별한다.
#[tauri::command]
fn cursor_on_taskbar() -> bool {
    #[cfg(windows)]
    unsafe {
        #[repr(C)]
        #[derive(Clone, Copy)]
        struct Point {
            x: i32,
            y: i32,
        }
        #[link(name = "user32")]
        extern "system" {
            fn GetCursorPos(point: *mut Point) -> i32;
            fn WindowFromPoint(point: Point) -> isize;
            fn GetAncestor(hwnd: isize, flags: u32) -> isize;
            fn GetClassNameW(hwnd: isize, name: *mut u16, max: i32) -> i32;
        }
        const GA_ROOT: u32 = 2;
        let mut point = Point { x: 0, y: 0 };
        if GetCursorPos(&mut point) == 0 {
            return false;
        }
        let root = GetAncestor(WindowFromPoint(point), GA_ROOT);
        if root == 0 {
            return false;
        }
        let mut buf = [0u16; 64];
        let n = GetClassNameW(root, buf.as_mut_ptr(), buf.len() as i32);
        let class = String::from_utf16_lossy(&buf[..n.max(0) as usize]);
        matches!(
            class.as_str(),
            "Shell_TrayWnd" | "Shell_SecondaryTrayWnd" | "TaskListThumbnailWnd" | "XamlExplorerHostIslandWindow"
        )
    }
    #[cfg(not(windows))]
    false
}

/// 11-18 지금 앞 창이 이 앱의 창인가. 작업표시줄 미리보기를 누르면 포커스 신호가 오지 않을 때가 있어 앞 창이 바뀌는 순간을 직접 본다.
#[tauri::command]
fn overlay_foreground() -> bool {
    #[cfg(windows)]
    unsafe {
        #[link(name = "user32")]
        extern "system" {
            fn GetForegroundWindow() -> isize;
            fn GetWindowThreadProcessId(hwnd: isize, pid: *mut u32) -> u32;
        }
        #[link(name = "kernel32")]
        extern "system" {
            fn GetCurrentProcessId() -> u32;
        }
        let mut pid: u32 = 0;
        GetWindowThreadProcessId(GetForegroundWindow(), &mut pid);
        pid == GetCurrentProcessId()
    }
    #[cfg(not(windows))]
    false
}

/// 진단 기록용(11-06): 지금 앞 창이 게임인가·오버레이인가·그 밖인가. 다른 프로그램 이름은 돌려주지 않는다(개인정보).
#[tauri::command]
fn get_foreground_kind() -> String {
    #[cfg(windows)]
    unsafe {
        #[link(name = "user32")]
        extern "system" {
            fn GetForegroundWindow() -> isize;
            fn GetWindowThreadProcessId(hwnd: isize, pid: *mut u32) -> u32;
        }
        #[link(name = "kernel32")]
        extern "system" {
            fn OpenProcess(access: u32, inherit: i32, pid: u32) -> isize;
            fn QueryFullProcessImageNameW(h: isize, flags: u32, buf: *mut u16, size: *mut u32) -> i32;
            fn CloseHandle(h: isize) -> i32;
            fn GetCurrentProcessId() -> u32;
        }
        let hwnd = GetForegroundWindow();
        if hwnd == 0 {
            return "none".into();
        }
        let mut pid: u32 = 0;
        GetWindowThreadProcessId(hwnd, &mut pid);
        if pid == GetCurrentProcessId() {
            return "overlay".into();
        }
        let h = OpenProcess(0x1000, 0, pid); // PROCESS_QUERY_LIMITED_INFORMATION
        if h == 0 {
            return "other".into();
        }
        let mut buf = [0u16; 520];
        let mut n: u32 = buf.len() as u32;
        let ok = QueryFullProcessImageNameW(h, 0, buf.as_mut_ptr(), &mut n);
        CloseHandle(h);
        if ok != 0 {
            let path = String::from_utf16_lossy(&buf[..n as usize]).to_ascii_lowercase();
            if path.ends_with("escapefromtarkov.exe") {
                return "game".into();
            }
        }
        "other".into()
    }
    #[cfg(not(windows))]
    {
        "other".into()
    }
}

/// 프런트 클릭 투과 폴링이 부른다. 반환 = 실제로 바꿨는가(같으면 아무것도 안 함).
/// label 없으면 본 창 — 11-12 나란히 보기와 함께 띄우는 미니맵 창("minimap")도 같은 방식으로(피드백 #61-5).
#[tauri::command]
fn set_click_through(app: tauri::AppHandle, ignore: bool, label: Option<String>) -> bool {
    match app.get_webview_window(label.as_deref().unwrap_or("main")) {
        Some(w) => apply_click_through(&w, ignore),
        None => false,
    }
}

/// Frontend-invokable passive reveal — used by the F2 / toggle handlers so a
/// re-shown price card doesn't pull focus off the game.
#[tauri::command]
fn show_overlay_passive(app: tauri::AppHandle, label: Option<String>) {
    if let Some(window) = app.get_webview_window(label.as_deref().unwrap_or("main")) {
        reveal_overlay_no_activate(&window);
    }
}

/// 11-17 나란히 보기 전환의 최대화 허용 바꾸기 — 바꾸는 동안 창이 숨겨지면 포커스 없이 다시 보이게 한다.
/// F2(조회 키)는 창을 SW_SHOWNOACTIVATE 로 직접 띄워서(reveal_overlay_no_activate) tao 는 창이 여전히 '숨김'인 줄 안다.
/// 그 상태에서 tao 의 창 플래그(최대화 허용)를 바꾸면 tao 가 자기 플래그로 스타일을 다시 계산하면서 창을 숨긴다
/// (실측: F2 로 띄운 뒤 나란히 보기를 켜거나 끄면 IsWindowVisible false — 사용자에겐 '최소화된 것처럼' 사라짐).
#[tauri::command]
fn set_maximizable_keep_visible(app: tauri::AppHandle, maximizable: bool) {
    let Some(window) = app.get_webview_window("main") else { return };
    let was = os_window_visible(&window);
    let _ = window.set_maximizable(maximizable);
    if was && !os_window_visible(&window) {
        reveal_overlay_no_activate(&window);
        println!("[window] maximizable={} hid the window — shown again (no activate)", maximizable);
    }
}

/// 11-17 나란히 보기에서 화면 위로 끌어 최대화된 창을 푼다 — set_maximizable 과 같은 이유로 F2 로 띄운 창이 숨지 않게.
/// (tao 는 플래그가 하나라도 바뀌면 apply_diff 끝에서 자기가 아는 보임 상태를 다시 적용한다 — 모르는 '보임'이면 SW_HIDE)
#[tauri::command]
fn unmaximize_keep_visible(app: tauri::AppHandle) {
    let Some(window) = app.get_webview_window("main") else { return };
    let was = os_window_visible(&window);
    let _ = window.unmaximize();
    if was && !os_window_visible(&window) {
        reveal_overlay_no_activate(&window);
        println!("[window] unmaximize hid the window — shown again (no activate)");
    }
}

/// 윈도우가 아는 '보임' 상태(tao 가 아는 값과 다를 수 있다).
#[cfg(windows)]
fn os_window_visible(window: &tauri::WebviewWindow) -> bool {
    #[link(name = "user32")]
    extern "system" {
        fn IsWindowVisible(hwnd: isize) -> i32;
    }
    match window.hwnd() {
        Ok(hwnd) => unsafe { IsWindowVisible(hwnd.0 as isize) != 0 },
        Err(_) => window.is_visible().unwrap_or(false),
    }
}

#[cfg(not(windows))]
fn os_window_visible(window: &tauri::WebviewWindow) -> bool {
    window.is_visible().unwrap_or(false)
}

/// Holds the spawned Python sidecar so we can kill it on app exit.
struct SidecarChild(Mutex<Option<CommandChild>>);

/// Set to true when the user actually wants to quit (tray "Exit" or
/// `exit_app` command). The window-close path checks this flag and, if
/// false, prevents the exit and hides to tray instead.
struct IsQuitting(AtomicBool);

/// 11-22 앞 실행이 비정상으로 끝났으면 그 설명(run_marker.rs) — 화면이 한 번 꺼내 하루 요약 ucx 로 센다.
/// 관리 상태(app.manage)로 두면 안 된다: Tauri 는 설정 파일의 창을 setup 보다 먼저 만들고, 창을 만드는 동안 화면의
/// 첫 호출이 처리돼 '상태 미등록'으로 실패했다(실앱 확인). setup 과 이 명령 중 먼저 오는 쪽에서 딱 한 번 판정한다.
static UNCLEAN_PREV: std::sync::OnceLock<Mutex<Option<String>>> = std::sync::OnceLock::new();

fn unclean_prev() -> &'static Mutex<Option<String>> {
    UNCLEAN_PREV.get_or_init(|| Mutex::new(run_marker::begin(env!("CARGO_PKG_VERSION"))))
}

#[tauri::command]
fn take_unclean_exit() -> Option<String> {
    unclean_prev().lock().ok().and_then(|mut g| g.take())
}

/// Tracks whether we've already shown the "minimized to tray" notification
/// this session. We only show it on the very first hide-to-tray so users
/// learn the tray icon exists, then stop nagging on every X click.
struct TrayNotifShown(AtomicBool);

/// The two global hotkeys we manage. We store the parsed `Shortcut` so the
/// pressed-shortcut handler can compare by equality and emit the right event
/// without dealing with string-format normalization (e.g. "Shift+F2" vs
/// "shift+f2").
#[derive(Default)]
struct HotkeyConfig {
    lookup: Option<Shortcut>,
    toggle: Option<Shortcut>,
    // 11-29 지도 층 단축키(위층·아래층) — 조회·토글과 달리 게임 전달(엿듣기)·마우스 없이 일반 등록만. 비우면 끔(기본)
    floor_up: Option<Shortcut>,
    floor_down: Option<Shortcut>,
    // 12-04 자동 조회 켜고 끄기(기본 없음) — 조회·토글처럼 게임 전달(엿듣기)·마우스 버튼도 된다
    auto: Option<Shortcut>,
    // 12-05 미니맵만 숨기기·보이기(기본 없음) — 카드 토글과 따로. 엿듣기 없이 일반 등록·마우스 버튼
    mini: Option<Shortcut>,
}
struct Hotkeys(Mutex<HotkeyConfig>);

/// Mouse-button hotkeys. tauri-plugin-global-shortcut is keyboard-only, so we
/// run a tiny background polling thread (~60 Hz via device_query) for mouse
/// side buttons and the wheel click. Same emit contract as the keyboard hotkey
/// handler — same cursor payload, same window-show fallback — so React doesn't
/// care which input bound the shortcut.
#[derive(Clone, Copy, PartialEq, Eq)]
enum MouseHotkeyButton {
    Middle, // wheel click
    X1,     // back / thumb-1
    X2,     // forward / thumb-2
}

impl MouseHotkeyButton {
    fn from_str(s: &str) -> Option<Self> {
        match s {
            "MouseMiddle" => Some(Self::Middle),
            "MouseX1" => Some(Self::X1),
            "MouseX2" => Some(Self::X2),
            _ => None,
        }
    }
    /// device_query indexes mouse buttons 1=Left, 2=Right, 3=Middle, 4=X1, 5=X2.
    fn device_index(self) -> usize {
        match self {
            Self::Middle => 3,
            Self::X1 => 4,
            Self::X2 => 5,
        }
    }
}

#[derive(Default, Clone, Copy)]
struct MouseHotkeyConfig {
    lookup: Option<MouseHotkeyButton>,
    toggle: Option<MouseHotkeyButton>,
    auto: Option<MouseHotkeyButton>,
    mini: Option<MouseHotkeyButton>,
}
struct MouseHotkeys(Arc<Mutex<MouseHotkeyConfig>>);

/// Cooperative stop flag for the mouse poller. Set on tray Exit /
/// exit_app / RunEvent::Exit so the thread gets one clean iteration to
/// notice and break out instead of being abruptly terminated mid-emit.
/// Closes the race with the installer hook's taskkill on auto-update.
struct MouseHotkeyStop(Arc<AtomicBool>);

/// "조회 키를 게임에도 전달" 모드. RegisterHotKey로 잡은 키는 OS가 가로채서 전경 앱(게임)에
/// 전달하지 않는다 — 일반 메시지도, Raw Input도 안 간다(2026-10-26 실험). 그래서 게임 스크린샷
/// 키와 같은 키를 쓰고 싶으면 등록 대신 **키 상태만 엿듣는다**(마우스 버튼과 같은 방식,
/// device_query/GetAsyncKeyState). 게임에 키를 넣어 주는 방식(SendInput)은 안티치트 쪽
/// 불확실성이 있어 쓰지 않는다.
/// `vk` = Windows 가상 키 코드. device_query 대신 GetAsyncKeyState를 직접 읽는 이유: 0x8000(지금
/// 눌림)만 보면 16ms 폴링 사이에 끝나는 짧은 누름을 놓친다(실행 시험에서 3/3 놓침). 0x0001(마지막
/// 호출 이후 눌린 적 있음) 비트까지 보면 놓치지 않는다.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
struct PollKey {
    vk: u16,
    shift: bool,
    ctrl: bool,
    alt: bool,
}

#[derive(Default, Clone, Copy)]
struct KeyPollConfig {
    lookup: Option<PollKey>,
    toggle: Option<PollKey>,
    auto: Option<PollKey>,
}
struct KeyPolls(Arc<Mutex<KeyPollConfig>>);
struct HotkeyPassthrough(AtomicBool);
/// 11-07 '작업표시줄에 표시'(프런트 설정, 기본 켬). tao 의 set_skip_taskbar 는 ITaskbarList DeleteTab/AddTab 이라 창을
/// 숨겼다 다시 보이면(트레이 → F2) Windows 가 버튼을 도로 붙인다 → 창을 보이는 모든 경로에서 다시 맞춘다(reapply_taskbar).
struct ShowInTaskbar(AtomicBool);

fn reapply_taskbar(window: &tauri::WebviewWindow) {
    let show = window.state::<ShowInTaskbar>().0.load(Ordering::SeqCst);
    let _ = window.set_skip_taskbar(!show);
}

#[tauri::command]
fn set_show_in_taskbar(app: tauri::AppHandle, show: bool) {
    app.state::<ShowInTaskbar>().0.store(show, Ordering::SeqCst);
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.set_skip_taskbar(!show);
    }
}

/// Tauri 가속기 문자열("Shift+F2", "F5", "Ctrl+Alt+K")을 폴링용 키로. 지원 안 하는 키면 None
/// → 호출 쪽이 RegisterHotKey로 되돌아간다(그 키는 게임과 공유 불가).
fn parse_poll_key(accelerator: &str) -> Option<PollKey> {
    let mut pk = PollKey { vk: 0, shift: false, ctrl: false, alt: false };
    let mut main: Option<u16> = None;
    for tok in accelerator.split('+').map(|s| s.trim()).filter(|s| !s.is_empty()) {
        let t = tok.to_ascii_lowercase();
        match t.as_str() {
            "shift" => pk.shift = true,
            "ctrl" | "control" | "commandorcontrol" | "cmdorctrl" | "command" | "super" | "meta" => pk.ctrl = true,
            "alt" | "option" => pk.alt = true,
            _ => {
                let b = t.as_bytes();
                let vk: u16 = if t.len() >= 2 && b[0] == b'f' && t[1..].chars().all(|c| c.is_ascii_digit()) {
                    // F1~F12 → VK_F1(0x70)~
                    match t[1..].parse::<u16>() {
                        Ok(n) if (1..=12).contains(&n) => 0x6F + n,
                        _ => return None,
                    }
                } else if t.len() == 1 && b[0].is_ascii_alphanumeric() {
                    b[0].to_ascii_uppercase() as u16 // 'A'..'Z' = 0x41.., '0'..'9' = 0x30..
                } else if let Some(d) = t.strip_prefix("digit").or_else(|| t.strip_prefix("key")) {
                    if d.len() == 1 && d.as_bytes()[0].is_ascii_alphanumeric() { d.as_bytes()[0].to_ascii_uppercase() as u16 } else { return None }
                } else {
                    match t.as_str() {
                        "insert" => 0x2D, "home" => 0x24, "end" => 0x23, "pageup" => 0x21, "pagedown" => 0x22,
                        "delete" => 0x2E, "capslock" => 0x14, "space" => 0x20, "tab" => 0x09, "enter" | "return" => 0x0D,
                        "`" | "backquote" | "grave" => 0xC0, "-" | "minus" => 0xBD, "=" | "equal" => 0xBB,
                        _ => return None,
                    }
                };
                if main.is_some() {
                    return None;
                }
                main = Some(vk);
            }
        }
    }
    pk.vk = main?;
    Some(pk)
}

/// 12-04 미니맵 잠깐 가리기 키 — 가로채지 않고 엿듣기만 한다(게임이 같은 키를 그대로 받는다). 마우스 휠·옆 버튼도 된다.
#[derive(Default)]
struct PeekBind {
    key: Option<PollKey>,
    /// 개발 시험용: 게임이 맨 앞이 아니어도 받는다
    any_window: bool,
    /// 키가 바뀔 때마다 1씩 — 폴링 스레드가 앞 키의 눌림 상태를 버린다
    rev: u32,
}
struct PeekKey(Arc<Mutex<PeekBind>>);

fn parse_peek_key(accelerator: &str) -> Option<PollKey> {
    let mouse = match accelerator {
        "MouseMiddle" => Some(0x04),
        "MouseX1" => Some(0x05),
        "MouseX2" => Some(0x06),
        // 12-06 사용자 '미니맵 숨기기가 원래 알트나 컨트롤 되는거 아니였나?': 이 칸은 GetAsyncKeyState 로 읽어 수식 키 하나만도 된다
        // (VK_CONTROL·VK_MENU = 왼쪽·오른쪽 둘 다). 전역 단축키 칸(RegisterHotKey)은 OS 가 수식 키 단독을 못 받아 그대로.
        "Ctrl" => Some(0x11),
        "Alt" => Some(0x12),
        _ => None,
    };
    match mouse {
        Some(vk) => Some(PollKey { vk, shift: false, ctrl: false, alt: false }),
        None => parse_poll_key(accelerator),
    }
}

/// 빈 값 = 끔.
#[tauri::command]
fn set_peek_key(app: tauri::AppHandle, accelerator: String, any_window: bool) -> Result<(), String> {
    let key = if accelerator.is_empty() {
        None
    } else {
        Some(parse_peek_key(&accelerator).ok_or_else(|| format!("unsupported key: {accelerator}"))?)
    };
    let state = app.state::<PeekKey>();
    let mut b = state.0.lock().unwrap();
    b.key = key;
    b.any_window = any_window;
    b.rev = b.rev.wrapping_add(1);
    println!("[hotkey] minimap peek = {accelerator}");
    Ok(())
}

/// 한 틱 판정. active = 우리가 '눌림'으로 받아들인 누름이 이어지는 중. ok = 새로 눌린 순간 게임이 앞이고 수식키가 맞음.
/// 반환 = (주 키 눌림, active, 누름 신호, 뗌 신호). 틱 사이의 짧은 탭은 누름·뗌을 같이 낸다.
fn peek_edge(prev_down: bool, active: bool, main_state: u16, ok: bool) -> (bool, bool, bool, bool) {
    let (press, down) = key_edge(prev_down, main_state, ok);
    let now_active = down && (active || press);
    (down, now_active, press, (active || press) && !down)
}

fn start_peek_watch(app: tauri::AppHandle, bind: Arc<Mutex<PeekBind>>) {
    thread::spawn(move || {
        let (mut down, mut active, mut rev, mut beat) = (false, false, 0u32, 0u32);
        loop {
            let (key, any, now_rev) = {
                let b = bind.lock().unwrap();
                (b.key, b.any_window, b.rev)
            };
            if now_rev != rev {
                rev = now_rev;
                if active {
                    active = false;
                    let _ = app.emit("mini-peek", "release");
                }
                // 키를 정하느라 누르고 있는 것은 누름으로 세지 않는다(0x0001 '눌린 적 있음'도 여기서 읽어 버린다)
                down = key.map(|k| async_key(k.vk) & 0x8000 != 0).unwrap_or(false);
            }
            let Some(k) = key else {
                thread::sleep(Duration::from_millis(250));
                continue;
            };
            let st = async_key(k.vk);
            // 정한 수식키는 눌려 있어야 하지만 더 눌린 것은 봐준다 — 달리기(Shift)·앉기(Ctrl)를 누른 채로도 들어야 한다
            let held = |vk: u16| async_key(vk) & 0x8000 != 0;
            let fresh = !down && st & 0x8001 != 0;
            let ok = fresh
                && (!k.shift || held(0x10))
                && (!k.ctrl || held(0x11))
                && (!k.alt || held(0x12))
                && (any || get_foreground_kind() == "game");
            let (d, a, press, release) = peek_edge(down, active, st, ok);
            down = d;
            active = a;
            if press {
                beat = 0;
                let _ = app.emit("mini-peek", "press");
            }
            if release {
                let _ = app.emit("mini-peek", "release");
            }
            if active {
                beat += 1;
                if beat % 30 == 0 {
                    let _ = app.emit("mini-peek", "held"); // 약 0.5초마다 — 화면이 뗌을 놓쳤는지 안다
                }
            }
            thread::sleep(Duration::from_millis(16));
        }
    });
}

#[cfg(test)]
mod peek_tests {
    use super::{parse_peek_key, peek_edge};
    const DOWN: u16 = 0x8000;
    const TAP: u16 = 0x0001;
    /// (주 키 상태, ok) 틱들 → 신호 문자열(P 누름 · R 뗌)
    fn run(steps: &[(u16, bool)]) -> String {
        let (mut d, mut a, mut out) = (false, false, String::new());
        for &(st, ok) in steps {
            let (nd, na, p, r) = peek_edge(d, a, st, ok);
            d = nd;
            a = na;
            if p {
                out.push('P');
            }
            if r {
                out.push('R');
            }
        }
        out
    }
    #[test]
    fn hold_then_release() {
        assert_eq!(run(&[(0, false), (DOWN | TAP, true), (DOWN, false), (DOWN, false), (0, false)]), "PR");
    }
    #[test]
    fn quick_tap_gives_press_and_release() {
        assert_eq!(run(&[(0, false), (TAP, true), (0, false)]), "PR");
    }
    #[test]
    fn press_outside_game_is_ignored_until_next_press() {
        // 다른 창에서 누른 채 게임으로 와도 새 누름이 아니다
        assert_eq!(run(&[(DOWN | TAP, false), (DOWN, true), (0, false), (DOWN | TAP, true), (0, false)]), "PR");
    }
    #[test]
    fn release_is_reported_even_if_game_lost_focus() {
        assert_eq!(run(&[(DOWN | TAP, true), (DOWN, false), (0, false)]), "PR");
    }
    #[test]
    fn keys_parse() {
        assert_eq!(parse_peek_key("CapsLock").unwrap().vk, 0x14);
        assert_eq!(parse_peek_key("MouseX2").unwrap().vk, 0x06);
        let k = parse_peek_key("Ctrl+M").unwrap();
        assert!(k.ctrl && k.vk == 0x4D);
        assert!(parse_peek_key("Nope").is_none());
        // 12-06 수식 키 하나만 — 주 키로 쓰고 수식키 조건은 없음(그 키 자체가 눌려 있으면 됨)
        let c = parse_peek_key("Ctrl").unwrap();
        assert!(c.vk == 0x11 && !c.ctrl && !c.alt && !c.shift);
        let a = parse_peek_key("Alt").unwrap();
        assert!(a.vk == 0x12 && !a.ctrl && !a.alt && !a.shift);
        assert!(parse_peek_key("Shift").is_none());
    }
}

/// 11-19 게임 안 O 키(탈출구 목록 보기) — 게임이 맨 앞일 때 누르면 'game-key-o' 이벤트(유닉스 초). 화면이 지도 상태
/// 요청에 실어 보내면 엔진이 그 뒤 15초 안의 스크린샷을 탈출구 목록 사진으로 읽는다(띠 판정 없이). 키를 읽기만 한다.
fn start_o_key_watch(app: tauri::AppHandle) {
    const VK_O: u16 = 0x4F;
    thread::spawn(move || {
        let mut was_down = false;
        loop {
            thread::sleep(Duration::from_millis(60));
            let down = async_key(VK_O) & 0x8000 != 0;
            if down && !was_down && get_foreground_kind() == "game" {
                let at = std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .map(|d| d.as_secs_f64())
                    .unwrap_or(0.0);
                let _ = app.emit("game-key-o", at);
            }
            was_down = down;
        }
    });
}

#[cfg(windows)]
fn async_key(vk: u16) -> u16 {
    #[link(name = "user32")]
    extern "system" {
        fn GetAsyncKeyState(vkey: i32) -> i16;
    }
    unsafe { GetAsyncKeyState(vk as i32) as u16 }
}
#[cfg(not(windows))]
fn async_key(_vk: u16) -> u16 {
    0
}

/// `main_state` = 주 키의 GetAsyncKeyState 값(호출 쪽이 한 번만 읽어 넘긴다 — 0x0001 비트는 읽으면
/// 지워지므로 조회·토글이 같은 키를 쓸 때 두 번 읽으면 둘째가 못 본다). 주 키는 "지금 눌림(0x8000)
/// 또는 지난 폴링 이후 눌린 적 있음(0x0001)". 수식키는 등록 방식과 똑같이 **정확히** 일치해야 한다 —
/// F2 바인딩은 Shift+F2에 울리지 않는다.
fn poll_mods_match(pk: &PollKey) -> bool {
    const VK_SHIFT: u16 = 0x10;
    const VK_CONTROL: u16 = 0x11;
    const VK_MENU: u16 = 0x12; // Alt
    let held = |vk: u16| async_key(vk) & 0x8000 != 0;
    pk.shift == held(VK_SHIFT) && pk.ctrl == held(VK_CONTROL) && pk.alt == held(VK_MENU)
}

/// 엿듣기 키 한 틱 판정 → (울림, 지금 주 키 눌림). 울림 = **주 키가 이번 틱에 새로 눌렸고**(0x8000 상승,
/// 또는 틱 사이 짧은 탭 = 0x0001 만 남음) **그 순간** 수식키가 정확히 일치할 때. 주 키를 누르고 있는 동안
/// 수식키만 바뀌는 건 새 누름이 아니다.
/// 2026-11-04: 예전엔 '주 키 눌림 && 수식키 일치' 조합의 상승을 봤다 — 조회 F2 + 토글 Shift+F2 일 때
/// Shift+F2 를 누르고 Shift 를 F2 보다 먼저 떼면 'F2 && Shift 없음' 이 새로 참이 돼 빈 곳 조회가 한 번 더 터졌다.
fn key_edge(prev_main_down: bool, main_state: u16, mods_match: bool) -> (bool, bool) {
    let down = main_state & 0x8000 != 0;
    let tapped = !down && main_state & 0x0001 != 0;
    let fired = mods_match && !prev_main_down && (down || tapped);
    (fired, down)
}

#[cfg(test)]
mod key_edge_tests {
    use super::key_edge;
    const DOWN: u16 = 0x8000;
    const TAP: u16 = 0x0001;
    /// 조회=F2(수식키 없음)·토글=Shift+F2 가 같은 주 키를 나눠 쓰는 상황을 틱 단위로 흉내 낸다.
    /// steps = (주 키 상태, Shift 눌림). 반환 = (조회 울린 횟수, 토글 울린 횟수)
    fn run(steps: &[(u16, bool)]) -> (u32, u32) {
        let (mut pl, mut pt, mut nl, mut nt) = (false, false, 0, 0);
        for &(st, shift) in steps {
            let (fl, dl) = key_edge(pl, st, !shift);
            let (ft, dt) = key_edge(pt, st, shift);
            pl = dl;
            pt = dt;
            nl += fl as u32;
            nt += ft as u32;
        }
        (nl, nt)
    }
    #[test]
    fn shift_f2_then_release_shift_first_does_not_fire_lookup() {
        // Shift 누름 → F2 누름(토글) → Shift 먼저 뗌(F2 계속 눌림) → F2 뗌
        assert_eq!(run(&[(0, true), (DOWN | TAP, true), (DOWN, true), (DOWN, false), (DOWN, false), (0, false)]), (0, 1));
    }
    #[test]
    fn shift_f2_release_f2_first() {
        assert_eq!(run(&[(0, true), (DOWN | TAP, true), (0, true), (0, false)]), (0, 1));
    }
    #[test]
    fn plain_f2_fires_lookup_once_while_held() {
        assert_eq!(run(&[(0, false), (DOWN | TAP, false), (DOWN, false), (DOWN, false), (0, false)]), (1, 0));
    }
    #[test]
    fn quick_tap_between_ticks_still_fires() {
        assert_eq!(run(&[(0, false), (TAP, false), (0, false)]), (1, 0));
        assert_eq!(run(&[(0, true), (TAP, true), (0, true)]), (0, 1));
    }
    #[test]
    fn f2_held_then_shift_pressed_is_not_toggle() {
        // F2 를 누른 채 Shift 를 눌러도 토글이 아니다(새 누름 아님)
        assert_eq!(run(&[(0, false), (DOWN | TAP, false), (DOWN, true), (DOWN, true), (0, true)]), (1, 0));
    }
    #[test]
    fn two_presses_fire_twice() {
        assert_eq!(run(&[(DOWN | TAP, false), (0, false), (DOWN | TAP, false), (0, false)]), (2, 0));
    }
}

fn notify_minimized_to_tray(app: &tauri::AppHandle) {
    // Only fire the notification on the first hide-to-tray of the session.
    // Repeating it on every X click is noisy; the user learns where the tray
    // icon is once and that's enough.
    if let Some(state) = app.try_state::<TrayNotifShown>() {
        if state.0.swap(true, Ordering::SeqCst) {
            return;
        }
    }
    let _ = app
        .notification()
        .builder()
        .title("Tarkov Price Overlay")
        .body("트레이로 숨겼어요. 다시 띄우려면 단축키(F2) 또는 트레이 아이콘 클릭.\nHidden to tray. Press your hotkey or click the tray icon to show again.")
        .show();
}

#[tauri::command]
fn get_cursor_position() -> CursorNow {
    let device_state = DeviceState::new();
    let mouse = device_state.get_mouse();
    // 11-08 '비켜 주기' 예외 키 — 게임이 앞이면 웹뷰는 키를 못 받으니 여기서 같이 읽는다(GetAsyncKeyState, 읽기만)
    let held = |vk: u16| async_key(vk) & 0x8000 != 0;
    let mods = (held(0x11) as u8) | ((held(0x10) as u8) << 1) | ((held(0x12) as u8) << 2); // Ctrl 1 · Shift 2 · Alt 4
    CursorNow {
        x: mouse.coords.0,
        y: mouse.coords.1,
        left: mouse.button_pressed.get(1).copied().unwrap_or(false), // [1] = VK_LBUTTON
        mods,
    }
}

/// get_cursor_position 응답 — CursorPos(이벤트 페이로드와 공용)에 수정 키 상태를 더한 것
#[derive(Clone, serde::Serialize)]
struct CursorNow {
    x: i32,
    y: i32,
    left: bool,
    /// 지금 누르고 있는 수정 키: Ctrl 1 · Shift 2 · Alt 4
    mods: u8,
}

#[tauri::command]
fn log_msg(msg: String) {
    println!("[react] {}", msg);
}

fn parse_accel(accelerator: &str) -> Result<Shortcut, String> {
    accelerator
        .parse::<Shortcut>()
        .map_err(|e| format!("parse({accelerator}) failed: {e}"))
}

/// Register or clear a keyboard hotkey slot. Empty `accelerator` clears the
/// slot — used when the user moves that slot's binding to a mouse button.
fn apply_keyboard_hotkey(
    app: &tauri::AppHandle,
    slot: &str,
    accelerator: &str,
) -> Result<(), String> {
    let gs = app.global_shortcut();
    let state = app.state::<Hotkeys>();
    let mut cfg = state.0.lock().unwrap();
    let old = match slot {
        "lookup" => cfg.lookup.take(),
        "toggle" => cfg.toggle.take(),
        "auto" => cfg.auto.take(),
        "mini" => cfg.mini.take(),
        _ => return Err(format!("unknown slot: {slot}")),
    };
    if let Some(o) = &old {
        let _ = gs.unregister(o.clone());
    }
    // 엿듣기 슬롯도 비운다 — 등록 방식이 바뀌어도 옛 바인딩이 같이 울리지 않게
    {
        let kstate = app.state::<KeyPolls>();
        let mut k = kstate.0.lock().unwrap();
        match slot {
            "lookup" => k.lookup = None,
            "auto" => k.auto = None,
            "toggle" => k.toggle = None,
            _ => {}
        }
    }
    if accelerator.is_empty() {
        println!("[hotkey] {slot} cleared");
        return Ok(());
    }
    let passthrough = app
        .try_state::<HotkeyPassthrough>()
        .map(|s| s.0.load(Ordering::SeqCst))
        .unwrap_or(false);
    // 미니맵 키는 게임에 넘길 일이 없어 엿듣기 없이 등록만 한다
    if passthrough && slot != "mini" {
        if let Some(pk) = parse_poll_key(accelerator) {
            let kstate = app.state::<KeyPolls>();
            let mut k = kstate.0.lock().unwrap();
            match slot {
                "lookup" => k.lookup = Some(pk),
                "auto" => k.auto = Some(pk),
                _ => k.toggle = Some(pk),
            }
            println!("[hotkey] {slot} passthrough(poll): {accelerator} → {pk:?}");
            return Ok(());
        }
        println!("[hotkey] {slot} passthrough unsupported for {accelerator} — falling back to RegisterHotKey");
    }
    let parsed = parse_accel(accelerator)?;
    if let Err(e) = gs.register(parsed.clone()) {
        // 12-18 주말 점검: 새 키가 실패하면 옛 키를 되돌린다 — 전엔 옛 키를 이미 풀어 둔 채 끝나 그 칸이 빈 자리가 됐다
        // (다른 프로그램이 새 키를 잡고 있을 때 토글·자동·미니 단축키가 통째로 사라짐)
        if let Some(o) = old {
            if gs.register(o.clone()).is_ok() {
                match slot {
                    "lookup" => cfg.lookup = Some(o),
                    "toggle" => cfg.toggle = Some(o),
                    "auto" => cfg.auto = Some(o),
                    "mini" => cfg.mini = Some(o),
                    _ => {}
                }
                println!("[hotkey] {slot} {accelerator} failed — restored the previous key");
            }
        }
        return Err(format!("register {slot}({accelerator}) failed: {e}"));
    }
    match slot {
        "lookup" => cfg.lookup = Some(parsed),
        "toggle" => cfg.toggle = Some(parsed),
        "auto" => cfg.auto = Some(parsed),
        "mini" => cfg.mini = Some(parsed),
        _ => unreachable!(),
    }
    println!("[hotkey] {slot} registered: {accelerator}");
    Ok(())
}

#[tauri::command]
fn register_lookup_hotkey(app: tauri::AppHandle, accelerator: String) -> Result<(), String> {
    apply_keyboard_hotkey(&app, "lookup", &accelerator)
}

#[tauri::command]
fn register_toggle_hotkey(app: tauri::AppHandle, accelerator: String) -> Result<(), String> {
    apply_keyboard_hotkey(&app, "toggle", &accelerator)
}

/// 12-04 자동 조회 켜고 끄기 단축키. 빈 문자열 = 없음(기본).
#[tauri::command]
fn register_auto_hotkey(app: tauri::AppHandle, accelerator: String) -> Result<(), String> {
    apply_keyboard_hotkey(&app, "auto", &accelerator)
}

/// 12-05 미니맵만 숨기기·보이기 단축키. 빈 문자열 = 없음(기본).
#[tauri::command]
fn register_mini_hotkey(app: tauri::AppHandle, accelerator: String) -> Result<(), String> {
    apply_keyboard_hotkey(&app, "mini", &accelerator)
}

#[tauri::command]
fn register_mini_mouse(app: tauri::AppHandle, button: String) -> Result<(), String> {
    apply_mouse_hotkey(&app, "mini", &button)
}

#[tauri::command]
fn register_auto_mouse(app: tauri::AppHandle, button: String) -> Result<(), String> {
    apply_mouse_hotkey(&app, "auto", &button)
}

/// 11-29 지도 층 단축키(사용 통계 분석 — 층 칩을 게임 중에 마우스로만 바꿨다). 빈 문자열 = 끔.
/// 조회·토글 키와 같으면 거절한다(그 키가 먹통이 되지 않게). 실패해도 다른 단축키는 그대로.
#[tauri::command]
fn register_floor_hotkeys(app: tauri::AppHandle, up: String, down: String) -> Result<(), String> {
    let gs = app.global_shortcut();
    let state = app.state::<Hotkeys>();
    let mut cfg = state.0.lock().unwrap();
    for old in [cfg.floor_up.take(), cfg.floor_down.take()].into_iter().flatten() {
        let _ = gs.unregister(old);
    }
    if up.is_empty() && down.is_empty() {
        println!("[hotkey] floor cleared");
        return Ok(());
    }
    let pu = parse_accel(&up)?;
    let pd = parse_accel(&down)?;
    if pu == pd || [Some(&pu), Some(&pd)].iter().any(|k| cfg.lookup.as_ref() == *k || cfg.toggle.as_ref() == *k || cfg.auto.as_ref() == *k || cfg.mini.as_ref() == *k) {
        return Err("floor hotkey clashes with another hotkey".into());
    }
    gs.register(pu.clone()).map_err(|e| format!("register floor_up({up}) failed: {e}"))?;
    if let Err(e) = gs.register(pd.clone()) {
        let _ = gs.unregister(pu);
        return Err(format!("register floor_down({down}) failed: {e}"));
    }
    cfg.floor_up = Some(pu);
    cfg.floor_down = Some(pd);
    println!("[hotkey] floor registered: {up} / {down}");
    Ok(())
}

/// 이 단축키를 누르면 숨은 창을 되살리나 — 자동 조회 켜고 끄기(hotkey-auto)는 화면을 건드리지 않는다
fn reveals_window(event_name: &str) -> bool {
    event_name != "hotkey-auto" && event_name != "hotkey-mini"
}

/// Set or clear the mouse-button hotkey for a slot. `button` is one of
/// "MouseMiddle" | "MouseX1" | "MouseX2", or empty string to clear that slot.
fn apply_mouse_hotkey(
    app: &tauri::AppHandle,
    slot: &str,
    button: &str,
) -> Result<(), String> {
    let parsed = if button.is_empty() {
        None
    } else {
        Some(MouseHotkeyButton::from_str(button)
            .ok_or_else(|| format!("unknown mouse button: {button}"))?)
    };
    let state = app.state::<MouseHotkeys>();
    let mut cfg = state.0.lock().unwrap();
    match slot {
        "lookup" => cfg.lookup = parsed,
        "toggle" => cfg.toggle = parsed,
        "auto" => cfg.auto = parsed,
        "mini" => cfg.mini = parsed,
        _ => return Err(format!("unknown slot: {slot}")),
    }
    println!("[hotkey] mouse {slot} = {button}");
    Ok(())
}

#[tauri::command]
fn register_lookup_mouse(app: tauri::AppHandle, button: String) -> Result<(), String> {
    apply_mouse_hotkey(&app, "lookup", &button)
}

#[tauri::command]
fn register_toggle_mouse(app: tauri::AppHandle, button: String) -> Result<(), String> {
    apply_mouse_hotkey(&app, "toggle", &button)
}

/// "조회 키를 게임에도 전달" 켜기/끄기. 프론트는 이걸 먼저 부른 뒤 register_*_hotkey를 다시
/// 불러 등록 방식을 바꾼다. 반환값 = 지금 lookup 가속기가 엿듣기로 표현 가능한지(아니면 공유 불가).
#[tauri::command]
fn set_hotkey_passthrough(app: tauri::AppHandle, enabled: bool) -> Result<(), String> {
    // 자동화 시험용 환경변수가 있으면 프론트의 저장값보다 우선(웹뷰 localStorage 없이 모드 고정)
    let enabled = match std::env::var("TPO_HOTKEY_PASSTHROUGH") {
        Ok(v) if v == "1" || v == "0" => v == "1",
        _ => enabled,
    };
    app.state::<HotkeyPassthrough>().0.store(enabled, Ordering::SeqCst);
    println!("[hotkey] passthrough = {enabled}");
    Ok(())
}

#[tauri::command]
fn hotkey_passthrough_supported(accelerator: String) -> bool {
    parse_poll_key(&accelerator).is_some()
}

/// Background poller that watches the three usable mouse buttons (middle, X1,
/// X2) and emits the same `hotkey-lookup` / `hotkey-toggle` events the
/// keyboard handler emits. Edge-triggered: only emits on the false→true
/// transition so a held button doesn't flood the channel.
fn spawn_mouse_hotkey_thread(
    app: tauri::AppHandle,
    cfg: Arc<Mutex<MouseHotkeyConfig>>,
    kcfg: Arc<Mutex<KeyPollConfig>>,
    stop: Arc<AtomicBool>,
) {
    thread::spawn(move || {
        let device_state = DeviceState::new();
        let mut prev_pressed = [false; 8];
        // 엿듣기 키(passthrough) — 마우스와 같은 edge 트리거
        let mut prev_key = [false; 3];
        // Buttons we actually care about. Left/Right are excluded — binding
        // them would steal normal game input and there's no good UX for it.
        const WATCHED: &[MouseHotkeyButton] = &[
            MouseHotkeyButton::Middle,
            MouseHotkeyButton::X1,
            MouseHotkeyButton::X2,
        ];
        loop {
            if stop.load(Ordering::SeqCst) {
                println!("[hotkey] mouse poller stopped");
                return;
            }
            let mouse = device_state.get_mouse();
            // device_query returns Vec<bool>; guard against shorter-than-expected.
            let pressed = &mouse.button_pressed;
            for &btn in WATCHED {
                let idx = btn.device_index();
                let now = pressed.get(idx).copied().unwrap_or(false);
                let was = prev_pressed[idx];
                if now && !was {
                    // Edge: button just went down. Decide which event slot,
                    // if any, this button is bound to.
                    let kind = {
                        let c = cfg.lock().unwrap();
                        if c.lookup == Some(btn) {
                            Some("hotkey-lookup")
                        } else if c.toggle == Some(btn) {
                            Some("hotkey-toggle")
                        } else if c.auto == Some(btn) {
                            Some("hotkey-auto")
                        } else if c.mini == Some(btn) {
                            Some("hotkey-mini")
                        } else {
                            None
                        }
                    };
                    if let Some(event_name) = kind {
                        // Same window-revival behavior as the keyboard hotkey
                        // path so users on a mouse binding aren't worse off
                        // when they've X-to-tray'd the overlay. Passive reveal
                        // (no activation) so it doesn't steal focus from the game.
                        if let Some(window) = app.get_webview_window("main").filter(|_| reveals_window(event_name)) {
                            if !window.is_visible().unwrap_or(true) {
                                reveal_overlay_no_activate(&window);
                            }
                        }
                        let pos = CursorPos {
                            x: mouse.coords.0,
                            y: mouse.coords.1,
                            left: false,
                        };
                        println!(
                            "[hotkey] {event_name} (mouse {idx}) cursor=({}, {})",
                            pos.x, pos.y
                        );
                        let _ = app.emit(event_name, pos);
                    }
                }
                prev_pressed[idx] = now;
            }
            // 키보드 엿듣기: 등록(RegisterHotKey) 대신 상태만 읽으므로 게임도 같은 키를 받는다.
            let kc = *kcfg.lock().unwrap();
            if kc.lookup.is_some() || kc.toggle.is_some() || kc.auto.is_some() {
                // 주 키 상태는 슬롯당 한 번만 읽는다(같은 키를 둘이 쓰면 공유)
                let s_lookup = kc.lookup.map(|p| async_key(p.vk)).unwrap_or(0);
                let s_toggle = match (kc.lookup, kc.toggle) {
                    (Some(a), Some(b)) if a.vk == b.vk => s_lookup,
                    (_, Some(b)) => async_key(b.vk),
                    _ => 0,
                };
                let s_auto = match (kc.auto, kc.lookup, kc.toggle) {
                    (Some(c), Some(a), _) if a.vk == c.vk => s_lookup,
                    (Some(c), _, Some(b)) if b.vk == c.vk => s_toggle,
                    (Some(c), _, _) => async_key(c.vk),
                    _ => 0,
                };
                for (i, (pk, state, event_name)) in [(kc.lookup, s_lookup, "hotkey-lookup"), (kc.toggle, s_toggle, "hotkey-toggle"), (kc.auto, s_auto, "hotkey-auto")]
                    .into_iter()
                    .enumerate()
                {
                    let (fired, main_down) = match pk {
                        Some(p) => key_edge(prev_key[i], state, poll_mods_match(&p)),
                        None => (false, false),
                    };
                    if fired {
                        if let Some(window) = app.get_webview_window("main").filter(|_| reveals_window(event_name)) {
                            if !window.is_visible().unwrap_or(true) {
                                reveal_overlay_no_activate(&window);
                            }
                        }
                        let pos = CursorPos {
                            x: mouse.coords.0,
                            y: mouse.coords.1,
                            left: false,
                        };
                        println!("[hotkey] {event_name} (passthrough {:?}) cursor=({}, {})", pk, pos.x, pos.y);
                        let _ = app.emit(event_name, pos);
                    }
                    prev_key[i] = main_down;
                }
            } else {
                prev_key = [false; 3];
            }
            thread::sleep(Duration::from_millis(16));
        }
    });
}

#[tauri::command]
fn unregister_all_hotkeys(app: tauri::AppHandle) -> Result<(), String> {
    let gs = app.global_shortcut();
    gs.unregister_all().map_err(|e| e.to_string())?;
    let state = app.state::<Hotkeys>();
    let mut cfg = state.0.lock().unwrap();
    cfg.lookup = None;
    cfg.toggle = None;
    cfg.auto = None;
    cfg.mini = None;
    // 12-04 위의 unregister_all 이 층 단축키도 풀므로 기억도 비운다(화면이 키 정하기가 끝나면 다시 건다)
    cfg.floor_up = None;
    cfg.floor_down = None;
    drop(cfg);
    // Clear mouse bindings too — "unregister all" should mean all input
    // sources, not just keyboard.
    let mstate = app.state::<MouseHotkeys>();
    let mut mcfg = mstate.0.lock().unwrap();
    mcfg.lookup = None;
    mcfg.toggle = None;
    mcfg.auto = None;
    mcfg.mini = None;
    drop(mcfg);
    let kstate = app.state::<KeyPolls>();
    let mut kcfg = kstate.0.lock().unwrap();
    kcfg.lookup = None;
    kcfg.toggle = None;
    kcfg.auto = None;
    println!("[hotkey] unregistered all (keyboard + mouse + passthrough)");
    Ok(())
}

/// Snap the main overlay window to the primary monitor's top-left corner.
/// Panic-button for users whose saved window position lands on a now-
/// disconnected secondary display. The React side also does this on
/// startup, but having a tray entry means a stranded user can recover
/// without restarting the app.
#[tauri::command]
fn recover_window_position(app: tauri::AppHandle) -> Result<(), String> {
    let Some(window) = app.get_webview_window("main") else {
        return Err("main window not found".into());
    };
    let monitor = window
        .primary_monitor()
        .map_err(|e| e.to_string())?
        .ok_or_else(|| "no primary monitor".to_string())?;
    let pos = monitor.position();
    // Inset by 40px so the overlay isn't flush against the screen edge —
    // the resize handle on the settings panel needs a little headroom.
    window
        .set_position(tauri::PhysicalPosition::new(pos.x + 40, pos.y + 40))
        .map_err(|e| e.to_string())?;
    window.show().map_err(|e| e.to_string())?;
    let _ = window.set_focus();
    println!(
        "[recover] window snapped to primary monitor at ({}, {})",
        pos.x + 40,
        pos.y + 40
    );
    // 12-19 주말 점검 app-072: 나란히 보기와 함께 띄운 미니맵 창도 — 전엔 본 창만 옮겨, 뺀 모니터에 남은 미니맵은 복구가 안 됐다.
    // 주 모니터 오른쪽 위(앱이 처음 띄우는 자리와 같은 기준)로. 보이기 여부는 앱이 정하므로 위치만 바꾼다.
    if let Some(mini) = app.get_webview_window("minimap") {
        let msize = monitor.size();
        let w = mini.outer_size().map(|s| s.width as i32).unwrap_or(300);
        let x = pos.x + msize.width as i32 - w - 40;
        let y = pos.y + (msize.height as f64 * 0.12) as i32;
        let _ = mini.set_position(tauri::PhysicalPosition::new(x, y));
        println!("[recover] minimap snapped to ({}, {})", x, y);
    }
    Ok(())
}

#[tauri::command]
fn hide_to_tray(app: tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        // 11-17 본 창도 hide_window_hard 로 — 한 번 숨긴 뒤 F2(포커스 없이 보이기, SW_SHOWNOACTIVATE)로 띄운 창은 tao 가
        // '숨김'으로 알고 있어 window.hide() 가 아무 일도 안 했다(실측: 두 번째 숨김 뒤에도 IsWindowVisible true, 미니맵 창과 같은 원인).
        hide_window_hard(&window);
        println!("[tray] window hidden to tray");
    }
    // Also hide the capture-region preview rectangles. They live in
    // separate always-on-top windows, so hiding the main overlay alone
    // leaves them floating with no UI to dismiss them.
    for label in ["preview-primary", "preview-ground", "preview-anchor", "minimap"] {
        if let Some(w) = app.get_webview_window(label) {
            hide_window_hard(&w);
        }
    }
    notify_minimized_to_tray(&app);
}

/// 11-18 '작업표시줄에 표시'가 켜져 있을 때의 창 내리기 — 카드만 숨기고 작업표시줄 버튼은 남긴다(누르면 카드가 다시 뜬다).
/// 창을 잠깐 최소화했다가 활성화 없이 되돌려 키보드 포커스를 아래 창(게임)에 돌려준다.
#[tauri::command]
fn hide_to_taskbar(app: tauri::AppHandle) {
    for label in ["preview-primary", "preview-ground", "preview-anchor", "minimap"] {
        if let Some(w) = app.get_webview_window(label) {
            hide_window_hard(&w);
        }
    }
    if let Some(window) = app.get_webview_window("main") {
        #[cfg(windows)]
        if let Ok(hwnd) = window.hwnd() {
            #[link(name = "user32")]
            extern "system" {
                fn ShowWindow(hwnd: isize, n_cmd_show: i32) -> i32;
            }
            const SW_MINIMIZE: i32 = 6;
            unsafe {
                ShowWindow(hwnd.0 as isize, SW_MINIMIZE);
            }
        }
        reveal_overlay_no_activate(&window);
    }
}

/// Show + position a preview-rect window (preview-primary / preview-ground).
/// Used by the settings panel: while the user is editing capture-region
/// offsets, a translucent red/yellow rectangle follows the cursor on screen
/// so they can see exactly where the capture box lands. Click-through is
/// enabled the first time the window is shown so the rectangle never blocks
/// clicks on the game underneath.
#[tauri::command]
fn show_preview_rect(
    app: tauri::AppHandle,
    label: String,
    x: i32,
    y: i32,
    width: u32,
    height: u32,
) -> Result<(), String> {
    let Some(window) = app.get_webview_window(&label) else {
        return Err(format!("preview window '{label}' not found"));
    };
    // Click-through so the user can interact with the game beneath the
    // rectangle. Idempotent on Windows, safe to call every move.
    let _ = window.set_ignore_cursor_events(true);
    // Only do the z-order bump on the transition from hidden -> shown.
    // The frontend polls show_preview_rect at 10Hz; toggling alwaysOnTop
    // 20 times/sec is wasted OS work when the window is already topmost
    // and visible. Re-asserting on every show-from-hidden is still
    // required so the rectangle ends up above the main overlay even if
    // the main was focused after the previous preview session.
    let was_visible = window.is_visible().unwrap_or(false);
    window
        .set_position(tauri::PhysicalPosition::new(x, y))
        .map_err(|e| e.to_string())?;
    window
        .set_size(tauri::PhysicalSize::new(width, height))
        .map_err(|e| e.to_string())?;
    window.show().map_err(|e| e.to_string())?;
    if !was_visible {
        let _ = window.set_always_on_top(false);
        let _ = window.set_always_on_top(true);
    }
    Ok(())
}

#[tauri::command]
fn hide_preview_rect(app: tauri::AppHandle, label: String) -> Result<(), String> {
    if let Some(window) = app.get_webview_window(&label) {
        hide_window_hard(&window);
    }
    Ok(())
}

/// 11-12 미니맵 창(나란히 보기와 함께, "minimap")은 reveal_overlay_no_activate(ShowWindow SW_SHOWNOACTIVATE)로 띄워서
/// tao 는 아직 '숨김'으로 알고 있다 → window.hide() 가 아무것도 안 했다(실측: hide 호출 ok 뒤에도 IsWindowVisible true).
/// tao hide 와 함께 Windows 에 직접 SW_HIDE 도 보낸다(이미 숨김이면 아무 일 없음).
fn hide_window_hard(window: &tauri::WebviewWindow) {
    let _ = window.hide();
    #[cfg(windows)]
    {
        #[link(name = "user32")]
        extern "system" {
            fn ShowWindow(hwnd: isize, n_cmd_show: i32) -> i32;
        }
        const SW_HIDE: i32 = 0;
        if let Ok(hwnd) = window.hwnd() {
            unsafe {
                ShowWindow(hwnd.0 as isize, SW_HIDE);
            }
        }
    }
}

/// True when the running .exe is part of a portable ZIP distribution.
///
/// portable.ps1 drops a `_portable.marker` file next to the exe at build
/// time; NSIS installs never have it. We use that to gate the in-app
/// auto-updater: portable users get a "open downloads page" link instead
/// of `update.downloadAndInstall()`, which would otherwise install a
/// *second* copy at the default NSIS path and leave the portable folder
/// pinned at the old version with no exe replacement.
#[tauri::command]
fn is_portable_install() -> bool {
    let Ok(exe_path) = std::env::current_exe() else {
        return false;
    };
    let Some(exe_dir) = exe_path.parent() else {
        return false;
    };
    exe_dir.join("_portable.marker").exists()
}

// ── 포터블 → 설치판 원클릭 전환 (1.2.7) ─────────────────────────────────────
// 포터블은 exe 를 스스로 바꿀 수 없어 옛 버전에 머문다. 업데이터의 설치 파일을 그대로 돌리면
// %LOCALAPPDATA%\Tarkov Price Overlay 에 설치판이 생기고, 데이터(WebView2 = %LOCALAPPDATA%\com.tarkov.overlay,
// 퀘스트 상태 = %LOCALAPPDATA%\TarkovPriceOverlay, 설치 ID = %PROGRAMDATA%)는 exe 위치와 무관해 그대로 이어진다.
// 함정: 업데이터는 설치 파일을 '업데이트 모드'(/UPDATE)로 돌리고, 그 모드에선 Tauri 템플릿이 시작 메뉴·바탕화면
// 바로가기 생성을 건너뛴다 → 전환 직후 바로가기 0개. 그래서 설치 직전에 이 표시 파일을 남기고,
// installer-hooks.nsh 의 POSTINSTALL 이 이 파일을 보면 바로가기를 만든다. 설치판 첫 실행이 읽고 지운다.
const PORTABLE_SWITCH_MARKER: &str = "from_portable.json";
const INSTALLED_EXE: &str = "tarkov-price-overlay.exe";

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

fn now_ms() -> u128 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_millis())
        .unwrap_or(0)
}

/// 포터블에서 '설치판으로 전환'을 누른 직후(설치 파일 실행 직전) 부른다.
#[tauri::command]
fn mark_portable_switch(app: tauri::AppHandle, from_version: String) -> Result<String, String> {
    let dir = app.path().app_local_data_dir().map_err(|e| e.to_string())?;
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let portable_dir = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|d| d.to_string_lossy().into_owned()))
        .unwrap_or_default();
    let body = serde_json::json!({
        "portable_dir": portable_dir,
        "from_version": from_version.chars().take(32).collect::<String>(),
        "ts": now_ms() as u64,
    });
    let path = dir.join(PORTABLE_SWITCH_MARKER);
    std::fs::write(&path, body.to_string()).map_err(|e| e.to_string())?;
    Ok(path.to_string_lossy().into_owned())
}

/// 설치판 첫 실행: 표시 파일이 있으면 내용을 돌려주고 지운다(한 번만). 바로가기가 실제로 생겼는지도 같이 본다.
#[tauri::command]
fn take_portable_switch(app: tauri::AppHandle) -> Option<serde_json::Value> {
    if is_portable_install() {
        return None;
    }
    let path = app.path().app_local_data_dir().ok()?.join(PORTABLE_SWITCH_MARKER);
    let raw = std::fs::read_to_string(&path).ok()?;
    let _ = std::fs::remove_file(&path);
    let mut v: serde_json::Value = serde_json::from_str(&raw).unwrap_or_else(|_| serde_json::json!({}));
    let lnk_name = format!("{}.lnk", product_name(&app));
    let lnk = |base: Option<std::path::PathBuf>| base.map(|b| b.join(&lnk_name).exists()).unwrap_or(false);
    let start_menu = lnk(std::env::var_os("APPDATA").map(|a| {
        std::path::PathBuf::from(a).join("Microsoft\\Windows\\Start Menu\\Programs")
    }));
    let desktop = lnk(app.path().desktop_dir().ok());
    if let Some(o) = v.as_object_mut() {
        o.insert("start_menu_shortcut".into(), start_menu.into());
        o.insert("desktop_shortcut".into(), desktop.into());
    }
    Some(v)
}

/// 레지스트리 제거 정보의 InstallLocation (NSIS 가 따옴표로 감싸 적는다). HKCU 먼저, 없으면 HKLM.
/// reg.exe 출력은 한국어 윈도우에서 cp949 라 한글 사용자 폴더 경로가 깨져서 API 로 UTF-16 을 직접 읽는다.
#[cfg(windows)]
fn registry_install_location(product: &str) -> Option<std::path::PathBuf> {
    use windows_sys::Win32::System::Registry::{RegGetValueW, HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, RRF_RT_REG_SZ};
    let wide = |s: &str| s.encode_utf16().chain(std::iter::once(0)).collect::<Vec<u16>>();
    let sub = wide(&format!("Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{product}"));
    let name = wide("InstallLocation");
    for root in [HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE] {
        let mut buf = vec![0u16; 2048];
        let mut size: u32 = (buf.len() * 2) as u32;
        // SAFETY: 버퍼 크기를 바이트로 넘기고, 성공 시 size 는 실제로 쓴 바이트 수(끝 NUL 포함)
        let rc = unsafe {
            RegGetValueW(root, sub.as_ptr(), name.as_ptr(), RRF_RT_REG_SZ, std::ptr::null_mut(), buf.as_mut_ptr().cast(), &mut size)
        };
        if rc != 0 {
            continue;
        }
        let n = (size as usize / 2).min(buf.len());
        let s = String::from_utf16_lossy(&buf[..n]);
        let v = s.trim_end_matches('\0').trim().trim_matches('"').trim();
        if !v.is_empty() {
            return Some(std::path::PathBuf::from(v));
        }
    }
    None
}

#[cfg(not(windows))]
fn registry_install_location(_product: &str) -> Option<std::path::PathBuf> {
    None
}

/// tauri.conf productName = NSIS 제거 정보 키 이름 = 바로가기 이름
fn product_name(app: &tauri::AppHandle) -> String {
    app.config().product_name.clone().unwrap_or_else(|| "Tarkov Price Overlay".into())
}

fn installed_copy_path(product: &str) -> Option<std::path::PathBuf> {
    let exe = registry_install_location(product)?.join(INSTALLED_EXE);
    if !exe.is_file() {
        return None;
    }
    // 지금 돌고 있는 exe 자신이면(설치 폴더에 포터블 표시가 있는 이상한 경우) 안내하지 않는다
    if let Ok(cur) = std::env::current_exe() {
        if cur.canonicalize().ok() == exe.canonicalize().ok() {
            return None;
        }
    }
    Some(exe)
}

/// 포터블 실행 중일 때만: 이 PC 에 설치판이 있으면 그 exe 경로.
#[tauri::command]
fn find_installed_copy(app: tauri::AppHandle) -> Option<String> {
    if !is_portable_install() {
        return None;
    }
    installed_copy_path(&product_name(&app)).map(|p| p.to_string_lossy().into_owned())
}

/// Windows 기본 프로그램의 전체 경로(12-05 보안 점검). 이름만 주면 Rust 는 이 앱 폴더부터 찾으므로
/// 사용자가 쓸 수 있는 설치 폴더에 같은 이름 파일이 놓이면 그게 실행된다(관리자 재실행 경로 포함).
/// %SystemRoot% 를 못 읽거나 파일이 없으면 예전처럼 이름만 쓴다.
fn system_exe(rel: &str, name: &str) -> std::path::PathBuf {
    let root = std::env::var_os("SystemRoot").map(std::path::PathBuf::from)
        .unwrap_or_else(|| std::path::PathBuf::from(r"C:\Windows"));
    let p = root.join(rel);
    if p.is_file() { p } else { std::path::PathBuf::from(name) }
}

fn powershell_exe() -> std::path::PathBuf {
    system_exe(r"System32\WindowsPowerShell\v1.0\powershell.exe", "powershell")
}

/// 설치판을 켜고 이 포터블은 끝낸다. 설치판이 단일 실행 잠금·사이드카 포트를 잡을 수 있게
/// 1.5초 뒤에 켜지도록 숨은 PowerShell 에 맡기고 바로 종료한다(relaunch_as_admin 과 같은 방식).
#[tauri::command]
fn launch_installed_copy(app: tauri::AppHandle) -> Result<(), String> {
    let exe = installed_copy_path(&product_name(&app)).ok_or_else(|| "installed copy not found".to_string())?;
    let exe_str = exe.to_string_lossy().replace('\'', "''");
    let mut cmd = std::process::Command::new(powershell_exe());
    cmd.args([
        "-NoProfile",
        "-WindowStyle",
        "Hidden",
        "-Command",
        &format!("Start-Sleep -Milliseconds 1500; Start-Process -FilePath '{exe_str}'"),
    ]);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    cmd.spawn().map_err(|e| format!("launch installed failed: {e}"))?;
    prepare_quit(app.clone());
    app.exit(0);
    Ok(())
}

/// 탐색기로 폴더 열기(옛 포터블 폴더 안내용). 실제 있는 폴더만.
#[tauri::command]
fn open_folder(path: String) -> Result<(), String> {
    let p = std::path::PathBuf::from(&path);
    if !p.is_dir() {
        return Err("folder not found".into());
    }
    std::process::Command::new(system_exe("explorer.exe", "explorer"))
        .arg(p)
        .spawn()
        .map(|_| ())
        .map_err(|e| e.to_string())
}

/// Resolve the stable, machine-wide install id and persist it.
///
/// The id used to live ONLY in WebView2 localStorage, which a reinstall, a
/// cache wipe, or a portable↔installer switch all clear — so one physical PC
/// minted a brand-new id (and looked like a new user) on every such event,
/// inflating the unique-user count. This stores it under
/// `%PROGRAMDATA%\TarkovPriceOverlay\install_id`: machine-wide (shared across
/// Windows accounts) and outside both the install dir and the WebView2 data
/// folder, so it survives all of the above → one id per PC.
///
/// `candidate` is the caller's current localStorage id (a UUID). If the file
/// already holds a valid id it wins — that's what keeps the id stable. Only
/// when the file is absent/corrupt do we adopt `candidate`, which PROMOTES an
/// existing user's localStorage id instead of resetting their identity. The
/// caller mirrors the returned value back into localStorage so both stores
/// agree. Best-effort: any filesystem failure falls back to returning
/// `candidate`, so telemetry keeps working (just not PC-stable) rather than
/// breaking.
#[tauri::command]
fn resolve_install_id(candidate: String) -> String {
    let valid = |s: &str| -> bool {
        s.len() == 36
            && s.as_bytes().iter().enumerate().all(|(i, &b)| match i {
                8 | 13 | 18 | 23 => b == b'-',
                _ => b.is_ascii_hexdigit(),
            })
    };

    let Some(program_data) = std::env::var_os("ProgramData") else {
        return candidate;
    };
    let dir = std::path::Path::new(&program_data).join("TarkovPriceOverlay");
    let file = dir.join("install_id");

    // Existing machine id wins: this is what makes the id survive reinstall,
    // cache wipe, portable↔installer, and second Windows accounts on the PC.
    if let Ok(existing) = std::fs::read_to_string(&file) {
        let existing = existing.trim();
        if valid(existing) {
            return existing.to_string();
        }
    }

    // First run on this PC (or a corrupt file): adopt the caller's id so an
    // existing user isn't reset, and persist it for next time.
    let id = candidate.trim().to_string();
    let _ = std::fs::create_dir_all(&dir);
    let _ = std::fs::write(&file, &id);
    id
}

/// 11-22 데이터 백업 복원을 수락하면 백업한 PC 의 설치 번호를 이 PC 가 이어받는다(사용자 결정 — 같은 사람이 PC 를 바꿔도
/// 통계에서 한 사람으로 남게). 형식(UUID 36자)이 맞을 때만 `install_id` 파일을 덮어쓴다. 성공하면 true.
#[tauri::command]
fn adopt_install_id(id: String) -> bool {
    let id = id.trim();
    let ok = id.len() == 36
        && id.as_bytes().iter().enumerate().all(|(i, &b)| match i {
            8 | 13 | 18 | 23 => b == b'-',
            _ => b.is_ascii_hexdigit(),
        });
    if !ok {
        return false;
    }
    let Some(program_data) = std::env::var_os("ProgramData") else {
        return false;
    };
    let dir = std::path::Path::new(&program_data).join("TarkovPriceOverlay");
    let _ = std::fs::create_dir_all(&dir);
    std::fs::write(dir.join("install_id"), id).is_ok()
}

/// 종료 준비만(quitting 플래그 + 마우스 훅 정지 + 사이드카 kill). 11-03: 받아 둔
/// 업데이트를 종료 때 설치할 때 설치 프로그램이 프로세스를 끝내기 전에 사이드카를
/// 먼저 정리하려고 exit_app 에서 분리했다.
#[tauri::command]
fn prepare_quit(app: tauri::AppHandle) {
    run_marker::end(); // 11-22 정상 종료 — 업데이트 설치 프로그램이 프로세스를 끝내기 전에도 여기를 지난다
    if let Some(state) = app.try_state::<IsQuitting>() {
        state.0.store(true, Ordering::SeqCst);
    }
    if let Some(state) = app.try_state::<MouseHotkeyStop>() {
        state.0.store(true, Ordering::SeqCst);
    }
    if let Some(state) = app.try_state::<SidecarChild>() {
        if let Some(child) = state.0.lock().unwrap().take() {
            let _ = child.kill();
            println!("[sidecar] killed on prepare_quit");
        }
    }
}

#[tauri::command]
fn exit_app(app: tauri::AppHandle) {
    prepare_quit(app.clone());
    app.exit(0);
}

/// Relaunch the app elevated. Tarkov runs as admin (BattlEye), so a non-
/// elevated overlay can't receive the F2 global hotkey or draw over the game
/// (Windows UIPI) — the #1 cause of "F2 does nothing in-game". This spawns an
/// elevated copy via the "runas" verb (UAC prompt) then quits this instance so
/// the elevated one takes over the single-instance lock + the sidecar's port.
#[tauri::command]
async fn relaunch_as_admin(app: tauri::AppHandle) -> Result<(), String> {
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    // Escape single quotes for the PowerShell single-quoted string literal.
    let exe_str = exe.to_string_lossy().replace('\'', "''");
    // 12-18 주말 점검: UAC 창에서 '아니요'를 누르면 아무것도 안 켜지는데 이 앱은 이미 꺼져 앱이 사라졌다 →
    // PowerShell 이 끝날 때까지(UAC 답까지) 기다려 실패(취소)면 끄지 않고 오류를 돌려준다(화면은 관리자 안내 띠 그대로).
    // async 명령이라 기다리는 동안 창은 멈추지 않는다.
    let ps = powershell_exe();
    // --wait-pid: 새(관리자) 앱이 이 앱이 꺼질 때까지 기다렸다 잠금을 잡게(pre_single_instance_guard)
    let cmd = format!(
        "Start-Process -FilePath '{exe_str}' -ArgumentList '--wait-pid','{}' -Verb RunAs -ErrorAction Stop",
        std::process::id()
    );
    let status = tauri::async_runtime::spawn_blocking(move || {
        std::process::Command::new(ps)
            .args(["-NoProfile", "-WindowStyle", "Hidden", "-Command", &cmd])
            .status()
    })
    .await
    .map_err(|e| format!("elevated relaunch failed: {e}"))?
    .map_err(|e| format!("elevated relaunch failed: {e}"))?;
    if !status.success() {
        println!("[admin] elevated relaunch cancelled or failed ({status}) — keeping this instance");
        return Err("elevated relaunch cancelled".into());
    }
    // Quit this (non-elevated) instance so the elevated copy can grab the
    // single-instance lock and re-bind the Python sidecar port. Same teardown
    // as tray Exit.
    if let Some(state) = app.try_state::<IsQuitting>() {
        state.0.store(true, Ordering::SeqCst);
    }
    if let Some(state) = app.try_state::<MouseHotkeyStop>() {
        state.0.store(true, Ordering::SeqCst);
    }
    if let Some(state) = app.try_state::<SidecarChild>() {
        if let Some(child) = state.0.lock().unwrap().take() {
            let _ = child.kill();
            println!("[sidecar] killed for elevated relaunch");
        }
    }
    app.exit(0);
    Ok(())
}

/// 12-18 주말 점검: 트레이 메뉴 항목(표시·설정·창 위치 복구·종료) — 화면 언어를 받으면 글자를 바꾼다(set_tray_lang).
/// 전엔 '표시 / Show' 처럼 한국어·영어 고정이라 ru·zh 화면에선 섞여 보였다. 화면이 언어를 알리기 전엔 그 고정 문구 그대로.
struct TrayItems(std::sync::Mutex<Vec<MenuItem<tauri::Wry>>>);

#[tauri::command]
fn set_tray_lang(app: tauri::AppHandle, lang: String) -> Result<(), String> {
    let texts: [&str; 4] = match lang.as_str() {
        "ko" => ["표시", "설정", "창 위치 복구", "종료"],
        "ru" => ["Показать", "Настройки", "Вернуть окно на место", "Выход"],
        "zh" => ["显示", "设置", "恢复窗口位置", "退出"],
        _ => ["Show", "Settings", "Recover position", "Exit"],
    };
    if let Some(state) = app.try_state::<TrayItems>() {
        for (item, text) in state.0.lock().unwrap().iter().zip(texts) {
            item.set_text(text).map_err(|e| e.to_string())?;
        }
    }
    Ok(())
}

/// Consecutive quick-death restart cap. A sidecar that keeps dying within a
/// minute is genuinely broken (missing _internal, port conflict, AV kill) —
/// looping forever would just burn CPU re-loading OCR models.
const SIDECAR_MAX_RESTARTS: u32 = 5;

/// 11-08 통계: 1.3.0 신규 설치 1곳이 조회 132건 중 ~119건 실패, 텔레메트리 sidecar_fail = dead:spawn_failed:_os_error_2_
/// (파일 없음 — 백신이 tarkov-server.exe 를 격리한 것으로 추정). 재시도 5번(~62초) 뒤에야 '앱을 다시 실행'만 알렸는데
/// 다시 실행해도 소용없다 → 띄우기가 '파일 없음'으로 실패하면 바로 웹뷰에 알린다(실행당 한 번). 재시도는 그대로.
static SIDECAR_MISSING_SENT: AtomicBool = AtomicBool::new(false);

/// 11-15 releases 이슈 #5: Windows 11 스마트 앱 컨트롤이 서명 없는 새 tarkov-server.exe 를 막으면 띄우기가
/// os error 4551("An Application Control policy has blocked this file")로 실패하고, 화면은 '엔진 시작 중'에 멈춰 있었다.
/// 재시도해도 같으니 바로 웹뷰에 알린다(실행당 한 번). 재시도는 그대로.
static SIDECAR_BLOCKED_SENT: AtomicBool = AtomicBool::new(false);

/// 12-06 통계: 1.3.8 에서 엔진이 0xC000001D(STATUS_ILLEGAL_INSTRUCTION — 이 CPU 가 못 도는 명령)로 연달아 죽어 포기한 PC 가
/// 나왔다(sidecar_fail dead:unexpected_exit_code=-1073741795, 파이썬 오류 꼬리표 없음 = 네이티브 코드에서 죽음). 한 번 그렇게
/// 죽으면 이번 실행 동안은 torch·oneDNN·OpenCV 를 AVX2 미만 경로로 띄우고(safe_cpu_env — 같은 OCR 결과·속도 확인), 실패 이유에
/// 이 CPU 의 기능 꼬리표(cpu_feature_tag)를 붙여 통계·화면이 'CPU 가 지원 안 함'과 '기능은 있는데 죽음(불안정)'을 가른다.
const STATUS_ILLEGAL_INSTRUCTION: i32 = 0xC000_001Du32 as i32;
static SIDECAR_SAFE_CPU: AtomicBool = AtomicBool::new(false);

/// 엔진 의존성(numpy 2.4 기본 = x86-64-v2, torch 는 AVX2 경로를 골라 씀)에 걸리는 CPU 기능 중 없는 것.
/// 모두 있으면 "ILLINS_cpuok"(오버클럭·언더볼트·CPU 불안정 쪽), 없으면 "ILLINS_no_v2_avx_avx2" 처럼.
fn cpu_feature_tag() -> String {
    #[cfg(target_arch = "x86_64")]
    {
        let mut miss: Vec<&str> = Vec::new();
        if !(std::arch::is_x86_feature_detected!("sse4.2") && std::arch::is_x86_feature_detected!("popcnt")) {
            miss.push("v2");
        }
        if !std::arch::is_x86_feature_detected!("avx") {
            miss.push("avx");
        }
        if !(std::arch::is_x86_feature_detected!("avx2") && std::arch::is_x86_feature_detected!("fma")) {
            miss.push("avx2");
        }
        if miss.is_empty() {
            "ILLINS_cpuok".to_string()
        } else {
            format!("ILLINS_no_{}", miss.join("_"))
        }
    }
    #[cfg(not(target_arch = "x86_64"))]
    {
        "ILLINS_arch".to_string()
    }
}

/// 안전 CPU 모드 환경 변수 — AVX2 이상 경로를 끈다(12-06 빌드 PC 에서 OCR 결과·시간 같음 확인).
/// OpenCV 는 모르는 이름이면 경고를 내므로 AVX2·FMA3·FP16 만.
const SAFE_CPU_ENV: [(&str, &str); 4] = [
    ("ATEN_CPU_CAPABILITY", "default"),
    ("ONEDNN_MAX_CPU_ISA", "SSE41"),
    ("NPY_DISABLE_CPU_FEATURES", "AVX2 FMA3 AVX512F AVX512CD AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL AVX512_SPR"),
    ("OPENCV_CPU_DISABLE", "AVX2,FMA3,FP16"),
];

/// 12-06 통계 후속: 그 PC 는 몇 분~수십 분 조회가 잘 되다 도중에 죽었다(CPU 기능은 있는데 불안정한 쪽으로 보임) — 앱을 다시 켜면
/// 다시 일반 모드로 떠 같은 일을 되풀이했다. 한 번 이 오류가 나면 표시 파일을 남겨 30일 동안은 켤 때부터 안전 CPU 모드로 띄운다.
/// 파일: %LOCALAPPDATA%\TarkovPriceOverlay\safe_cpu — 마지막으로 이 오류가 난 unix 초.
const SAFE_CPU_KEEP_SECS: u64 = 30 * 24 * 3600;

fn safe_cpu_marker() -> Option<std::path::PathBuf> {
    let base = std::env::var_os("LOCALAPPDATA")?;
    Some(std::path::PathBuf::from(base).join("TarkovPriceOverlay").join("safe_cpu"))
}

fn unix_now() -> u64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)
}

/// 표시 파일 내용(마지막 오류 시각)이 아직 유효한지 — 30일 안이면 안전 모드
fn safe_cpu_still_valid(content: &str, now: u64) -> bool {
    content.trim().parse::<u64>().map(|t| now.saturating_sub(t) < SAFE_CPU_KEEP_SECS).unwrap_or(false)
}

fn safe_cpu_persisted() -> bool {
    safe_cpu_marker()
        .and_then(|p| std::fs::read_to_string(p).ok())
        .is_some_and(|c| safe_cpu_still_valid(&c, unix_now()))
}

/// 12-14 피드백 진단 첨부: 엔진(CPU) 상태 한 줄 — 엔진이 죽어 있어도 셸이 대답한다. 로컬 값만(밖으로 보내지 않음, 진단 첨부를 켠 피드백에만 실림).
/// cpu=<ILLINS_cpuok|ILLINS_no_…> 안전모드=<이번 실행 0|1> 표시=<safe_cpu 파일: 없음|n일 전>
#[tauri::command]
fn engine_diag() -> String {
    let mark = safe_cpu_marker()
        .and_then(|p| std::fs::read_to_string(p).ok())
        .and_then(|c| c.trim().parse::<u64>().ok())
        .map(|t| format!("{}일 전", unix_now().saturating_sub(t) / 86400))
        .unwrap_or_else(|| "없음".to_string());
    format!(
        "cpu={} 안전모드={} 표시={}",
        cpu_feature_tag(),
        if SIDECAR_SAFE_CPU.load(Ordering::SeqCst) { 1 } else { 0 },
        mark
    )
}

fn persist_safe_cpu() {
    if let Some(p) = safe_cpu_marker() {
        if let Some(dir) = p.parent() {
            let _ = std::fs::create_dir_all(dir);
        }
        let _ = std::fs::write(p, unix_now().to_string());
    }
}

/// 11-11 받아 둔 업데이트를 다음 실행 때 설치할지 — 게임(EscapeFromTarkov.exe)이 켜져 있으면 설치·재시작하지 않는다.
/// 앞 창 종류(foreground_kind)는 게임이 맨 앞일 때만 잡혀서, 게임을 켜 둔 채 다른 창을 보고 있으면 놓친다 → 프로세스 목록으로 본다.
#[tauri::command]
fn game_running() -> bool {
    #[cfg(windows)]
    unsafe {
        use windows_sys::Win32::Foundation::{CloseHandle, INVALID_HANDLE_VALUE};
        use windows_sys::Win32::System::Diagnostics::ToolHelp::{
            CreateToolhelp32Snapshot, Process32FirstW, Process32NextW, PROCESSENTRY32W, TH32CS_SNAPPROCESS,
        };
        let snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
        if snap == INVALID_HANDLE_VALUE {
            return true; // 모르면 '게임 중'으로 — 설치를 미루는 쪽이 안전
        }
        let mut found = false;
        let mut e: PROCESSENTRY32W = std::mem::zeroed();
        e.dwSize = std::mem::size_of::<PROCESSENTRY32W>() as u32;
        if Process32FirstW(snap, &mut e) != 0 {
            loop {
                let len = e.szExeFile.iter().position(|&c| c == 0).unwrap_or(e.szExeFile.len());
                if String::from_utf16_lossy(&e.szExeFile[..len]).eq_ignore_ascii_case("escapefromtarkov.exe") {
                    found = true;
                    break;
                }
                if Process32NextW(snap, &mut e) == 0 {
                    break;
                }
            }
        }
        CloseHandle(snap);
        found
    }
    #[cfg(not(windows))]
    {
        false
    }
}

/// 11-10 통계: 앱 자원 사용량 표본 — 이 앱 아래 프로세스 전체(화면 WebView2 + 시세 엔진)의 누적 CPU 시간(ms)과 메모리(작업 집합).
/// 시세 엔진(tarkov-server*)은 따로 센다. 웹뷰가 1분 간격 두 번 읽어 '가만히 있을 때 CPU'를 계산해 하루 요약에 싣는다.
/// 내용(경로·창 제목)은 보지 않고 숫자만.
#[tauri::command]
fn proc_usage() -> serde_json::Value {
    #[cfg(windows)]
    {
        proc_usage_windows()
    }
    #[cfg(not(windows))]
    {
        serde_json::json!({})
    }
}

#[cfg(windows)]
fn proc_usage_windows() -> serde_json::Value {
    use windows_sys::Win32::Foundation::{CloseHandle, FILETIME, INVALID_HANDLE_VALUE};
    use windows_sys::Win32::System::Diagnostics::ToolHelp::{
        CreateToolhelp32Snapshot, Process32FirstW, Process32NextW, PROCESSENTRY32W, TH32CS_SNAPPROCESS,
    };
    use windows_sys::Win32::System::ProcessStatus::{GetProcessMemoryInfo, PROCESS_MEMORY_COUNTERS};
    use windows_sys::Win32::System::Threading::{
        GetCurrentProcessId, GetProcessTimes, OpenProcess, PROCESS_QUERY_LIMITED_INFORMATION,
    };
    let ft = |f: &FILETIME| ((f.dwHighDateTime as u64) << 32) | f.dwLowDateTime as u64;
    unsafe {
        let me = GetCurrentProcessId();
        let snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
        if snap == INVALID_HANDLE_VALUE {
            return serde_json::json!({});
        }
        let mut procs: Vec<(u32, u32, String)> = Vec::new();
        let mut e: PROCESSENTRY32W = std::mem::zeroed();
        e.dwSize = std::mem::size_of::<PROCESSENTRY32W>() as u32;
        if Process32FirstW(snap, &mut e) != 0 {
            loop {
                let len = e.szExeFile.iter().position(|&c| c == 0).unwrap_or(e.szExeFile.len());
                procs.push((e.th32ProcessID, e.th32ParentProcessID, String::from_utf16_lossy(&e.szExeFile[..len]).to_lowercase()));
                if Process32NextW(snap, &mut e) == 0 {
                    break;
                }
            }
        }
        CloseHandle(snap);
        // 이 앱과 그 아래 프로세스(웹뷰·시세 엔진) — 부모 번호를 따라 내려간다
        let mut set: Vec<u32> = vec![me];
        let mut i = 0;
        while i < set.len() {
            let p = set[i];
            for (pid, ppid, _) in &procs {
                if *ppid == p && *pid != 0 && *pid != p && !set.contains(pid) {
                    set.push(*pid);
                }
            }
            i += 1;
        }
        let (mut acpu, mut amem, mut scpu, mut smem, mut n) = (0u64, 0u64, 0u64, 0u64, 0u32);
        for pid in &set {
            let name = procs.iter().find(|x| x.0 == *pid).map(|x| x.2.as_str()).unwrap_or("");
            let h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, *pid);
            if h.is_null() {
                continue;
            }
            let (mut c0, mut x0, mut k0, mut u0): (FILETIME, FILETIME, FILETIME, FILETIME) =
                (std::mem::zeroed(), std::mem::zeroed(), std::mem::zeroed(), std::mem::zeroed());
            let cpu = if GetProcessTimes(h, &mut c0, &mut x0, &mut k0, &mut u0) != 0 { (ft(&k0) + ft(&u0)) / 10_000 } else { 0 };
            let mut m: PROCESS_MEMORY_COUNTERS = std::mem::zeroed();
            m.cb = std::mem::size_of::<PROCESS_MEMORY_COUNTERS>() as u32;
            let mem = if GetProcessMemoryInfo(h, &mut m, m.cb) != 0 { m.WorkingSetSize as u64 } else { 0 };
            CloseHandle(h);
            if name.starts_with("tarkov-server") {
                scpu += cpu;
                smem += mem;
            } else {
                acpu += cpu;
                amem += mem;
            }
            n += 1;
        }
        serde_json::json!({ "app_cpu_ms": acpu, "app_mem_mb": amem / 1_048_576, "sc_cpu_ms": scpu, "sc_mem_mb": smem / 1_048_576, "procs": n })
    }
}

/// 웹뷰가 뜰 때 묻는다 — 사이드카는 웹뷰가 듣기 전에 띄우므로 첫 실패 이벤트는 놓친다(11-08 재현).
#[tauri::command]
fn sidecar_missing_state() -> bool {
    SIDECAR_MISSING_SENT.load(Ordering::SeqCst)
}

#[tauri::command]
fn sidecar_blocked_state() -> bool {
    SIDECAR_BLOCKED_SENT.load(Ordering::SeqCst)
}

/// 11-19 다른 프로그램이 엔진 포트를 잡고 있어 기다리는 중인가 — 앱 시작 때 바로 걸리면 웹뷰가 이벤트를 못 듣는다.
#[tauri::command]
fn sidecar_port_busy_state() -> bool {
    SIDECAR_PORT_BUSY_SENT.load(Ordering::SeqCst)
}

fn sidecar_blocked(err: &str) -> bool {
    err.contains("os error 4551") || err.contains("Application Control policy")
}

fn sidecar_missing(err: &str) -> bool {
    if err.contains("os error 2") || err.contains("os error 3") {
        return true;
    }
    // 11-15: 파이썬 코드 묶음이 exe 옆 tarkov-server.pkg 로 나뉘었다(spec append_pkg=False) — 백신이 둘 중 하나만 치워도 못 뜬다
    std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|d| !d.join("tarkov-server.exe").exists() || !d.join("tarkov-server.pkg").exists()))
        .unwrap_or(false)
}

fn is_quitting(app: &tauri::AppHandle) -> bool {
    app.try_state::<IsQuitting>()
        .map(|s| s.0.load(Ordering::SeqCst))
        // No state (shutdown teardown) → treat as quitting, never respawn.
        .unwrap_or(true)
}

/// 11-18 통계: 1.3.2 에서 엔진이 '종료 코드 1'로 거듭 꺼지는 사람이 늘었는데(27명) 이유가 안 보였다.
/// 엔진 오류 출력의 한 줄에서 **오류 이름과 번호만** 뽑는다(예: "OSError: [WinError 10048] ..." → "OSError_10048",
/// uvicorn "ERROR: [Errno 10048] error while attempting to bind ..." → "bind_10048"). 경로·사용자 이름·메시지 문장은 담지 않는다.
/// 오류 줄이 아니면 None.
fn sidecar_err_tag(line: &str) -> Option<String> {
    let line = line.trim();
    if line.is_empty() {
        return None;
    }
    // [Errno 10048] / [WinError 5] / [Errno 2] 의 번호
    let errno = ["[WinError ", "[Errno "].iter().find_map(|k| {
        let i = line.find(k)? + k.len();
        let n: String = line[i..].chars().take_while(|c| c.is_ascii_digit()).collect();
        if n.is_empty() { None } else { Some(n) }
    });
    let head = line.split(':').next().unwrap_or("").trim();
    let class_like = !head.is_empty()
        && head.chars().all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '.')
        && (head.ends_with("Error") || head.ends_with("Exception") || head.ends_with("Exit") || head.ends_with("Interrupt"));
    let name = if class_like {
        head.rsplit('.').next().unwrap_or(head).to_string() // 모듈 경로(a.b.ErrorName)는 뺀다
    } else if head == "ERROR" && line.contains("bind") {
        "bind".to_string()
    } else if head == "ERROR" {
        "uvicorn_error".to_string()
    } else {
        return None;
    };
    let tag = match errno {
        Some(n) => format!("{name}_{n}"),
        None => name,
    };
    Some(tag.chars().filter(|c| c.is_ascii_alphanumeric() || *c == '_').take(40).collect())
}

/// 11-19 통계: 1.3.3·1.3.4 의 엔진 '종료 코드 1'은 전부 포트 8765 충돌(bind_10048)이었다. 재현 결과 앱만 비정상 종료되면
/// 엔진이 혼자 남아 포트를 계속 잡고, 다시 켠 앱의 새 엔진은 5번 실패한 뒤 포기했다.
/// 포트 주인이 남은 우리 엔진이면 끄고 새로 띄우고, 다른 프로그램이면 건드리지 않고 사용자에게 알린다.
/// 11-23 엔진 포트 후보(깃허브 이슈 #3: Anki 확장 AnkiConnect 가 8765 를 기본으로 써서 엔진이 끝내 못 떴다). 앞에서부터
/// 비어 있거나 남은 우리 엔진이 잡은 첫 포트를 쓰고, 엔진에는 TPO_ENGINE_PORT 로 넘긴다. 화면은 engine_port 명령·'engine-port'
/// 알림으로 받는다(src/engine.ts). 가이드 사이트도 같은 순서로 찾으니 바꾸면 가이드 사이트도 같이 고칠 것.
const SIDECAR_PORTS: [u16; 3] = [8765, 18765, 28765];
static SIDECAR_PORT: std::sync::atomic::AtomicU16 = std::sync::atomic::AtomicU16::new(8765);
static SIDECAR_PORT_CHOSEN: AtomicBool = AtomicBool::new(false);
static SIDECAR_PORT_BUSY_SENT: AtomicBool = AtomicBool::new(false);

fn sidecar_port() -> u16 {
    SIDECAR_PORT.load(Ordering::SeqCst)
}

/// 11-23 점검: 엔진이 붙지 못한 포트(비트 = SIDECAR_PORTS 순서). 주인이 안 보이는 실패도 있어서다 — Windows 예약 포트 범위
/// (Hyper-V·WSL, bind_10013)나 끌 수 없는 옛 엔진(관리자 실행 때 남은 것) — 이번 실행 동안은 다음 후보를 먼저 쓴다.
static SIDECAR_PORT_BAD: std::sync::atomic::AtomicU8 = std::sync::atomic::AtomicU8::new(0);

fn port_bit(port: u16) -> u8 {
    SIDECAR_PORTS.iter().position(|&p| p == port).map_or(0, |i| 1 << i)
}

/// 후보 중 쓸 수 있는 첫 포트(비었거나 남은 우리 엔진). 못 붙었던 포트는 뒤로 미루고, 그것밖에 없으면 그거라도 다시 쓴다.
/// 모두 다른 프로그램이 잡고 있으면 None.
fn pick_sidecar_port() -> Option<u16> {
    let usable: Vec<u16> = SIDECAR_PORTS
        .into_iter()
        .filter(|&p| !matches!(sidecar_port_owner_of(p), PortOwner::Other))
        .collect();
    choose_port(&usable, SIDECAR_PORT_BAD.load(Ordering::SeqCst))
}

fn port_is_bad(port: u16) -> bool {
    SIDECAR_PORT_BAD.load(Ordering::SeqCst) & port_bit(port) != 0
}

/// 쓸 수 있는 후보(순서대로) 중 못 붙었던 적 없는 첫 포트, 없으면 첫 후보
fn choose_port(usable: &[u16], bad: u8) -> Option<u16> {
    usable.iter().copied().find(|&p| bad & port_bit(p) == 0).or_else(|| usable.first().copied())
}

/// 고른 포트를 기억하고, 바뀌었으면 화면에 알린다.
fn set_sidecar_port(app: &tauri::AppHandle, port: u16) {
    SIDECAR_PORT_CHOSEN.store(true, Ordering::SeqCst);
    if SIDECAR_PORT.swap(port, Ordering::SeqCst) != port {
        println!("[sidecar] engine port -> {port}");
        let _ = app.emit("engine-port", port);
    }
}

/// 화면이 쓰는 엔진 포트. 창이 setup(엔진 실행)보다 먼저 만들어져 화면이 먼저 물을 수 있으므로, 아직 안 골랐으면 여기서 고른다
/// (엔진 실행 때 같은 규칙으로 다시 고르니 결과가 같다 — 다르면 'engine-port' 알림으로 고쳐진다).
#[tauri::command]
fn engine_port() -> u16 {
    if !SIDECAR_PORT_CHOSEN.swap(true, Ordering::SeqCst) {
        if let Some(p) = pick_sidecar_port() {
            SIDECAR_PORT.store(p, Ordering::SeqCst);
        }
    }
    sidecar_port()
}

enum PortOwner {
    Free,
    OwnEngine(u32),
    Other,
}

fn sidecar_port_owner() -> PortOwner {
    sidecar_port_owner_of(sidecar_port())
}

#[cfg(windows)]
fn sidecar_port_owner_of(port: u16) -> PortOwner {
    use windows_sys::Win32::Foundation::{CloseHandle, NO_ERROR};
    use windows_sys::Win32::NetworkManagement::IpHelper::{
        GetExtendedTcpTable, MIB_TCPTABLE_OWNER_PID, TCP_TABLE_OWNER_PID_LISTENER,
    };
    use windows_sys::Win32::System::Threading::{
        OpenProcess, QueryFullProcessImageNameW, PROCESS_QUERY_LIMITED_INFORMATION,
    };
    const AF_INET: u32 = 2;
    unsafe {
        let mut size = 0u32;
        GetExtendedTcpTable(std::ptr::null_mut(), &mut size, 0, AF_INET, TCP_TABLE_OWNER_PID_LISTENER, 0);
        // u32 정렬을 지키려고 u32 버퍼를 쓴다
        let mut buf = vec![0u32; (size as usize).div_ceil(4) + 1];
        if GetExtendedTcpTable(buf.as_mut_ptr().cast(), &mut size, 0, AF_INET, TCP_TABLE_OWNER_PID_LISTENER, 0) != NO_ERROR {
            return PortOwner::Free;
        }
        let table = &*(buf.as_ptr() as *const MIB_TCPTABLE_OWNER_PID);
        let rows = std::slice::from_raw_parts(table.table.as_ptr(), table.dwNumEntries as usize);
        let Some(row) = rows.iter().find(|r| u16::from_be(r.dwLocalPort as u16) == port) else {
            return PortOwner::Free;
        };
        let pid = row.dwOwningPid;
        let process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid);
        if process.is_null() {
            return PortOwner::Other;
        }
        let mut name = [0u16; 520];
        let mut len = name.len() as u32;
        let ok = QueryFullProcessImageNameW(process, 0, name.as_mut_ptr(), &mut len);
        CloseHandle(process);
        if ok == 0 {
            return PortOwner::Other;
        }
        let path = String::from_utf16_lossy(&name[..len as usize]).to_ascii_lowercase();
        let file = path.rsplit('\\').next().unwrap_or("");
        if file.starts_with("tarkov-server") {
            PortOwner::OwnEngine(pid)
        } else {
            PortOwner::Other
        }
    }
}

#[cfg(not(windows))]
fn sidecar_port_owner_of(_port: u16) -> PortOwner {
    PortOwner::Free
}

/// 지난 실행에서 혼자 남은 우리 엔진을 끈다. 두 번째 실행은 single-instance 가 먼저 끝내므로 지금 쓰는 엔진을 끄지 않는다.
#[cfg(windows)]
fn clear_stale_sidecar() {
    use windows_sys::Win32::Foundation::CloseHandle;
    use windows_sys::Win32::System::Threading::{
        OpenProcess, TerminateProcess, WaitForSingleObject, PROCESS_SYNCHRONIZE, PROCESS_TERMINATE,
    };
    // 11-23 후보 포트 모두 — 지난 실행의 엔진이 다른 후보 포트에 남아 있을 수 있다
    for port in SIDECAR_PORTS {
        let PortOwner::OwnEngine(pid) = sidecar_port_owner_of(port) else {
            continue;
        };
        unsafe {
            let process = OpenProcess(PROCESS_TERMINATE | PROCESS_SYNCHRONIZE, 0, pid);
            if process.is_null() {
                eprintln!("[sidecar] stale engine holds port {port} but cannot be closed");
                continue;
            }
            if TerminateProcess(process, 0) != 0 {
                WaitForSingleObject(process, 2000);
                println!("[sidecar] closed a stale engine left by a previous run (port {port})");
            }
            CloseHandle(process);
        }
    }
}

#[cfg(not(windows))]
fn clear_stale_sidecar() {}

/// 앱이 어떤 식으로 끝나도 엔진이 함께 꺼지게 작업 개체에 넣는다. 실패해도 시작 때 clear_stale_sidecar 가 정리한다.
#[cfg(windows)]
fn tie_sidecar_to_app(pid: u32) {
    use std::sync::OnceLock;
    use windows_sys::Win32::Foundation::CloseHandle;
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation, SetInformationJobObject,
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };
    use windows_sys::Win32::System::Threading::{OpenProcess, PROCESS_SET_QUOTA, PROCESS_TERMINATE};
    static JOB: OnceLock<usize> = OnceLock::new();
    unsafe {
        let job = *JOB.get_or_init(|| {
            let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
            if job.is_null() {
                return 0;
            }
            let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            SetInformationJobObject(
                job,
                JobObjectExtendedLimitInformation,
                (&info as *const JOBOBJECT_EXTENDED_LIMIT_INFORMATION).cast(),
                std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
            );
            job as usize // 앱이 끝날 때까지 닫지 않는다 — 닫히는 순간 엔진이 함께 꺼진다
        });
        if job == 0 {
            return;
        }
        let process = OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, 0, pid);
        if !process.is_null() {
            AssignProcessToJobObject(job as _, process);
            CloseHandle(process);
        }
    }
}

#[cfg(not(windows))]
fn tie_sidecar_to_app(_pid: u32) {}

/// Schedule a sidecar respawn 2s out, respecting the consecutive-failure
/// budget. Shared by every failure path (unexpected exit, channel closed
/// without Terminated, spawn error) so none of them silently gives up while
/// budget remains. Re-checks IsQuitting after the sleep — a respawn landing
/// mid-shutdown would leak a zombie tarkov-server nothing is left to kill.
fn schedule_sidecar_restart(app: tauri::AppHandle, next: u32, why: &str) {
    if next > SIDECAR_MAX_RESTARTS {
        eprintln!(
            "[sidecar] restart limit reached ({why}) - giving up (lookups fail until app restart)"
        );
        // Tell the webview so it can stop promising "auto-recovering" — at
        // this point only an app restart brings lookups back, and the user
        // deserves accurate instructions instead of an infinite F2 loop.
        // 11-03: 마지막 실패 이유를 같이 보낸다(텔레메트리 sidecar_fail dead:<이유>).
        let _ = app.emit("sidecar-dead", why.to_string());
        return;
    }
    // 11-09 통계: 재시작이 몇 번 일어나는지(하루 요약 sr) — 포기 전의 조용한 재시작은 웹뷰가 몰랐다
    // 12-14 이유도 같이('다음 번호|이유') — 화면이 연속 조회 실패 기록(help engine_fail)에 마지막 종료 코드를 붙인다
    let _ = app.emit("sidecar-restart", format!("{next}|{why}"));
    // Exponential backoff (2,4,8,16,32s ≈ 62s window): a fixed 2s delay
    // burned the whole budget in ~10s, which is SHORTER than a typical
    // on-access AV scan of a fresh unsigned PyInstaller exe — the exact
    // failure this retry exists for. Crash-loop protection is preserved
    // (still a hard 5-attempt cap between healthy runs).
    let delay = Duration::from_secs(2u64 << (next.saturating_sub(1)).min(4));
    eprintln!(
        "[sidecar] {why} - restarting ({next}/{SIDECAR_MAX_RESTARTS}) in {}s",
        delay.as_secs()
    );
    // Plain OS thread for the delay: no tokio dep and spawn() is thread-safe.
    thread::spawn(move || {
        thread::sleep(delay);
        if is_quitting(&app) {
            println!("[sidecar] restart cancelled - app is quitting");
            return;
        }
        spawn_and_watch_sidecar(app, next);
    });
}

/// 11-19 엔진 포트를 다른 프로그램이 잡고 있으면 엔진을 띄우지 않는다. 띄워도 모델(8~10초·약 800MB)을 다 올린 뒤에야 포트를
/// 못 열어 꺼지고, 예전엔 그걸 재시도 5번(약 62초) 되풀이했다. 대신 웹뷰에 알리고 5초마다 포트만 확인하다가 비면 띄운다.
/// 재시도 횟수는 쓰지 않는다(다른 프로그램이 오래 잡고 있어도 놓는 순간 살아나게).
const PORT_WAIT_SECS: u64 = 5;

fn wait_port_then_spawn(app: tauri::AppHandle, attempt: u32) {
    if !SIDECAR_PORT_BUSY_SENT.swap(true, Ordering::SeqCst) {
        let _ = app.emit("sidecar-port-busy", ());
    }
    eprintln!("[sidecar] ports {SIDECAR_PORTS:?} are all held by other programs - waiting instead of starting the engine");
    thread::spawn(move || loop {
        thread::sleep(Duration::from_secs(PORT_WAIT_SECS));
        if is_quitting(&app) {
            return;
        }
        if pick_sidecar_port().is_some() {
            println!("[sidecar] an engine port is free again - starting the engine");
            SIDECAR_PORT_BUSY_SENT.store(false, Ordering::SeqCst);
            let _ = app.emit("sidecar-port-free", ());
            spawn_and_watch_sidecar(app, attempt);
            return;
        }
    });
}

/// Spawn the Python sidecar and babysit it. If it dies while the app is NOT
/// quitting (crash/OOM/AV kill), respawn after 2s so lookups self-heal instead
/// of failing with "Failed to fetch" until an app restart — the most common
/// user-reported connection error. A sidecar that survived 60s+ resets the
/// attempt counter (transient crash, not a crash loop).
fn spawn_and_watch_sidecar(app: tauri::AppHandle, attempt: u32) {
    clear_stale_sidecar();
    let Some(port) = pick_sidecar_port() else {
        wait_port_then_spawn(app, attempt);
        return;
    };
    set_sidecar_port(&app, port);
    let cmd = match app.shell().sidecar("tarkov-server") {
        Ok(c) => {
            let mut c = c.env("TPO_ENGINE_PORT", port.to_string());
            if cfg!(debug_assertions) {
                c = c.env("TPO_APP_DEV", "1"); // 12-18: 엔진이 개발 출처(localhost:1420)를 받는 것은 `tauri dev` 때만
            }
            if !SIDECAR_SAFE_CPU.load(Ordering::SeqCst) && safe_cpu_persisted() {
                SIDECAR_SAFE_CPU.store(true, Ordering::SeqCst); // 지난 실행(30일 안)에 이 오류가 났던 PC — 켤 때부터
            }
            if SIDECAR_SAFE_CPU.load(Ordering::SeqCst) {
                println!("[sidecar] safe CPU mode (after illegal instruction) - AVX2+ paths off");
                for (k, v) in SAFE_CPU_ENV {
                    c = c.env(k, v);
                }
            }
            c
        }
        Err(e) => {
            // Config-level failure (bad externalBin) — retrying won't help,
            // but it shares the budget so a fluke still gets another shot.
            let why = format!("sidecar() failed: {e}");
            if sidecar_missing(&why) && !SIDECAR_MISSING_SENT.swap(true, Ordering::SeqCst) {
                let _ = app.emit("sidecar-missing", ());
            }
            schedule_sidecar_restart(app, attempt + 1, &why);
            return;
        }
    };
    let (mut rx, child) = match cmd.spawn() {
        Ok(v) => v,
        Err(e) => {
            // Transient spawn failures are REAL: AV scanners briefly lock
            // fresh PyInstaller exes. Retry within the same budget instead
            // of giving up on the very failure mode we built this for.
            let why = format!("spawn failed: {e}");
            if sidecar_blocked(&why) && !SIDECAR_BLOCKED_SENT.swap(true, Ordering::SeqCst) {
                eprintln!("[sidecar] blocked by Windows application control (Smart App Control?) - telling the webview");
                let _ = app.emit("sidecar-blocked", ());
            }
            if sidecar_missing(&why) && !SIDECAR_MISSING_SENT.swap(true, Ordering::SeqCst) {
                eprintln!("[sidecar] executable missing - telling the webview (likely AV quarantine)");
                let _ = app.emit("sidecar-missing", ());
            }
            schedule_sidecar_restart(app, attempt + 1, &why);
            return;
        }
    };
    println!("[sidecar] tarkov-server spawned (attempt {attempt})");
    tie_sidecar_to_app(child.pid());
    // 11-09 검토: 첫 시도만 '파일 없음'(백신이 검사 중 잠깐 치움)이고 재시도가 성공하면 플래그를 풀어 웹뷰가 잘못 안내하지 않게
    SIDECAR_MISSING_SENT.store(false, Ordering::SeqCst);
    SIDECAR_BLOCKED_SENT.store(false, Ordering::SeqCst);
    if let Some(state) = app.try_state::<SidecarChild>() {
        *state.0.lock().unwrap() = Some(child);
    }
    // TOCTOU close: if the user hit Exit between our spawn and the store
    // above, the exit path's take()+kill saw None and this child would
    // outlive the app. The exit paths set IsQuitting BEFORE taking, so
    // checking it after storing guarantees one side performs the kill.
    if is_quitting(&app) {
        if let Some(state) = app.try_state::<SidecarChild>() {
            if let Some(c) = state.0.lock().unwrap().take() {
                let _ = c.kill();
                println!("[sidecar] killed right after spawn - app is quitting");
            }
        }
        return;
    }

    let started = std::time::Instant::now();
    // Forward sidecar stdout/stderr into our own console for debugging and
    // watch for termination. `saw_terminated` covers the channel closing
    // WITHOUT a Terminated event (e.g. plugin-side wait() error emits
    // CommandEvent::Error then drops the sender) — the sidecar is just as
    // dead in that case and must heal the same way.
    tauri::async_runtime::spawn(async move {
        let mut saw_terminated = false;
        let mut exit_code: Option<i32> = None;
        let mut last_err: Option<String> = None; // 엔진 오류 출력의 마지막 오류 이름(sidecar_err_tag)
        while let Some(event) = rx.recv().await {
            match event {
                CommandEvent::Stdout(line) => {
                    println!("[sidecar/out] {}", String::from_utf8_lossy(&line));
                }
                CommandEvent::Stderr(line) => {
                    let text = String::from_utf8_lossy(&line);
                    eprintln!("[sidecar/err] {}", text);
                    for l in text.lines() {
                        if let Some(tag) = sidecar_err_tag(l) {
                            last_err = Some(tag);
                        }
                    }
                }
                CommandEvent::Error(e) => {
                    eprintln!("[sidecar] command event error: {e}");
                }
                CommandEvent::Terminated(payload) => {
                    saw_terminated = true;
                    exit_code = payload.code;
                    println!("[sidecar] terminated: code={:?}", payload.code);
                    break;
                }
                _ => {}
            }
        }
        if is_quitting(&app) {
            return; // expected teardown — exit paths already killed it
        }
        let next = if started.elapsed().as_secs() >= 60 {
            1 // lived long enough — treat as a fresh transient crash
        } else {
            attempt + 1
        };
        let mut why = if saw_terminated {
            match exit_code {
                Some(c) => format!("unexpected exit code={c}"),
                None => "unexpected exit".to_string(),
            }
        } else {
            "event channel closed without Terminated".to_string()
        };
        if next == 1 {
            SIDECAR_PORT_BUSY_SENT.store(false, Ordering::SeqCst);
        }
        if exit_code == Some(STATUS_ILLEGAL_INSTRUCTION) && last_err.is_none() {
            // 12-06 이 CPU 가 못 도는 명령 — 다음부터 안전 CPU 모드로 띄우고, 그래도 죽으면 꼬리표 끝에 _safe
            let was_safe = SIDECAR_SAFE_CPU.swap(true, Ordering::SeqCst);
            persist_safe_cpu(); // 다음 실행도 켤 때부터 안전 모드(30일)
            let tag = cpu_feature_tag();
            eprintln!("[sidecar] illegal instruction (0xC000001D) - {tag}, safe CPU mode was {was_safe}");
            // 하루 요약 eil + 12-14 실행당 1번 바로 기록(sidecar_fail illins:<태그>[_safe]) — 60초 넘게 살다 죽으면 포기(dead)로 안 가
            // 기록이 안 남던 것(1.3.9 안전 모드로도 조회 24번 전부 실패한 PC). _safe = 안전 CPU 모드로 띄운 엔진도 같은 오류로 죽음
            let _ = app.emit("sidecar-illins", format!("{tag}{}", if was_safe { "_safe" } else { "" }));
            why = format!("{why}|{tag}{}", if was_safe { "_safe" } else { "" });
        }
        if let Some(tag) = &last_err {
            // 포트 충돌이면 주인 종류만 붙인다(프로그램 이름·경로는 보내지 않는다)
            let bind = tag.starts_with("bind_");
            let owner = match (bind, sidecar_port_owner()) {
                (true, PortOwner::Other) => "_other",
                (true, PortOwner::OwnEngine(_)) => "_own",
                _ => "",
            };
            why = format!("{why}|{tag}{owner}"); // 텔레메트리 sidecar_fail dead:<이유>|<오류 이름_번호>[_other|_own]
            if bind {
                // 11-23 이 포트에 못 붙었다 — 띄우는 사이 다른 프로그램이 잡음(10048)·Windows 예약 범위(10013, 주인이 안 보임)·
                // 끌 수 없는 옛 엔진. 전엔 10048+다른 프로그램만 다음 후보로 넘겨 나머지는 같은 포트만 5번 다시 하다 포기했다.
                // 다음 후보가 있으면 바로 그 포트로, 모두 다른 프로그램이 잡고 있으면 빌 때까지 기다린다(그때만 'busy' 안내 —
                // 다음 후보로 넘어갈 때 보내면 엔진이 뜨는 동안 '세 포트 모두 사용 중' 안내가 틀리게 남았다).
                let failed = sidecar_port();
                SIDECAR_PORT_BAD.fetch_or(port_bit(failed), Ordering::SeqCst);
                match pick_sidecar_port() {
                    Some(p) if !port_is_bad(p) => {
                        spawn_and_watch_sidecar(app, next);
                        return;
                    }
                    None => {
                        wait_port_then_spawn(app, next);
                        return;
                    }
                    _ => {} // 남은 후보가 모두 못 붙었던 포트 — 보통 재시도(간격을 두고)
                }
            }
        }
        schedule_sidecar_restart(app, next, &why);
    });
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
/// 12-18 주말 점검(app-027): 단일 실행 플러그인보다 먼저 도는 두 가지.
/// ① `--wait-pid <pid>`: 관리자로 다시 켤 때(relaunch_as_admin) 옛 앱이 꺼질 때까지 최대 15초 기다린다 — 옛 앱은 UAC 답을
///    받은 뒤에야 끄므로, 안 기다리면 새 앱이 옛 잠금을 보고 '이미 실행 중'으로 스스로 꺼져 둘 다 사라질 수 있다.
/// ② 관리자 앱이 이미 떠 있는데 일반 권한으로 또 켜면, 관리자 쪽 잠금(뮤텍스)을 열 권한이 없어 CreateMutexW 가
///    ERROR_ALREADY_EXISTS 대신 ERROR_ACCESS_DENIED 를 받는다 — 플러그인은 앞의 것만 보므로 두 번째 앱이 그대로 떴다
///    (트레이 아이콘 두 개·엔진 포트 충돌). 같은 이름 잠금을 전체 권한으로 열어 보고 '거부'면 안내 창을 띄우고 끝낸다.
#[cfg(windows)]
fn pre_single_instance_guard() {
    use windows_sys::Win32::Foundation::{CloseHandle, GetLastError, ERROR_ACCESS_DENIED};
    use windows_sys::Win32::System::Threading::{OpenMutexW, OpenProcess, WaitForSingleObject};
    let args: Vec<String> = std::env::args().collect();
    if let Some(pid) = args
        .iter()
        .position(|a| a == "--wait-pid")
        .and_then(|i| args.get(i + 1))
        .and_then(|v| v.parse::<u32>().ok())
    {
        unsafe {
            let h = OpenProcess(0x0010_0000 /* SYNCHRONIZE */, 0, pid);
            if !h.is_null() {
                WaitForSingleObject(h, 15_000);
                CloseHandle(h);
            }
        }
        println!("[single-instance] waited for previous instance {pid}");
    }
    let name: Vec<u16> = "com.tarkov.overlay-sim".encode_utf16().chain(Some(0)).collect();
    unsafe {
        let h = OpenMutexW(0x001F_0001 /* MUTEX_ALL_ACCESS */, 0, name.as_ptr());
        if !h.is_null() {
            CloseHandle(h);
            return;
        }
        if GetLastError() != ERROR_ACCESS_DENIED {
            return;
        }
        #[link(name = "user32")]
        extern "system" {
            fn MessageBoxW(hwnd: *mut core::ffi::c_void, text: *const u16, caption: *const u16, utype: u32) -> i32;
        }
        let text: Vec<u16> = "Tarkov Price Overlay 가 이미 관리자 권한으로 실행 중이에요 — 트레이 아이콘을 확인하세요.\nAlready running as administrator — check the tray icon."
            .encode_utf16()
            .chain(Some(0))
            .collect();
        let caption: Vec<u16> = "Tarkov Price Overlay".encode_utf16().chain(Some(0)).collect();
        MessageBoxW(core::ptr::null_mut(), text.as_ptr(), caption.as_ptr(), 0x40 /* MB_ICONINFORMATION */);
    }
    std::process::exit(0);
}

pub fn run() {
    #[cfg(windows)]
    pre_single_instance_guard();
    let app = tauri::Builder::default()
        // MUST be the first plugin: on a second launch this fires in the
        // ALREADY-RUNNING instance (the new process then exits itself), so we
        // never spawn a duplicate window / Python sidecar / tray icon. Reveal
        // the existing window and tell the user it's already running — that's
        // the reported bug: tray icons stacking up because users couldn't tell
        // the app was already open.
        .plugin(tauri_plugin_single_instance::init(|app, _argv, _cwd| {
            println!("[single-instance] second launch blocked; surfacing existing window");
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.show();
                let _ = window.unminimize();
                reapply_taskbar(&window);
                let _ = window.set_focus();
            }
            let _ = app
                .notification()
                .builder()
                .title("Tarkov Price Overlay")
                .body("이미 실행 중이에요 — 트레이 아이콘을 확인하세요.\nAlready running — check the tray icon.")
                .show();
        }))
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, shortcut, event| {
                    if event.state != ShortcutState::Pressed {
                        return;
                    }
                    // Decide event kind by comparing the pressed shortcut to
                    // the two registered ones. This avoids any string-format
                    // ambiguity ("Shift+F2" vs "shift+f2", etc.).
                    let kind = {
                        let state = app.state::<Hotkeys>();
                        let cfg = state.0.lock().unwrap();
                        if cfg.lookup.as_ref() == Some(shortcut) {
                            Some("hotkey-lookup")
                        } else if cfg.toggle.as_ref() == Some(shortcut) {
                            Some("hotkey-toggle")
                        } else if cfg.floor_up.as_ref() == Some(shortcut) {
                            Some("hotkey-floor-up")
                        } else if cfg.floor_down.as_ref() == Some(shortcut) {
                            Some("hotkey-floor-down")
                        } else if cfg.auto.as_ref() == Some(shortcut) {
                            Some("hotkey-auto")
                        } else if cfg.mini.as_ref() == Some(shortcut) {
                            Some("hotkey-mini")
                        } else {
                            None
                        }
                    };
                    // 11-29 층 단축키는 지도(본 창·미니맵 창)에만 알린다 — 창을 띄우거나 커서를 읽지 않는다(조회와 달리 화면이 바뀌면 안 됨)
                    // 12-04 자동 조회 켜고 끄기도 같다 — 창은 그대로 두고 알리기만
                    if let Some(ev @ ("hotkey-floor-up" | "hotkey-floor-down" | "hotkey-auto" | "hotkey-mini")) = kind {
                        println!("[hotkey] {ev}");
                        let _ = app.emit(ev, ());
                        return;
                    }
                    let Some(event_name) = kind else {
                        println!("[hotkey] {shortcut:?} pressed but unmapped");
                        return;
                    };
                    // If the window is hidden (user clicked X → hide_to_tray),
                    // bring it back so the next emit has somewhere to render.
                    // If the window is hidden (user clicked X → hide_to_tray),
                    // bring it back so the next emit has somewhere to render.
                    // Passive reveal (no activation): a normal show()+set_focus()
                    // here stole focus from the game, so ESC/Tab went to the
                    // overlay instead of closing the inventory (1.1.1/1.1.2 bug).
                    if let Some(window) = app.get_webview_window("main") {
                        if !window.is_visible().unwrap_or(true) {
                            reveal_overlay_no_activate(&window);
                        }
                    }
                    let device_state = DeviceState::new();
                    let mouse = device_state.get_mouse();
                    let pos = CursorPos {
                        x: mouse.coords.0,
                        y: mouse.coords.1,
                        left: false,
                    };
                    println!(
                        "[hotkey] {event_name} ({shortcut:?}) cursor=({}, {})",
                        pos.x, pos.y
                    );
                    let _ = app.emit(event_name, pos);
                })
                .build(),
        )
        .manage(SidecarChild(Mutex::new(None)))
        .manage(update_cache::SavedUpdate::default())
        .manage(IsQuitting(AtomicBool::new(false)))
        .manage(TrayNotifShown(AtomicBool::new(false)))
        .manage(ShowInTaskbar(AtomicBool::new(true)))
        .manage(Hotkeys(Mutex::new(HotkeyConfig::default())))
        .manage(MouseHotkeys(Arc::new(Mutex::new(MouseHotkeyConfig::default()))))
        .manage(MouseHotkeyStop(Arc::new(AtomicBool::new(false))))
        .manage(PeekKey(Arc::new(Mutex::new(PeekBind::default()))))
        .manage(KeyPolls(Arc::new(Mutex::new(KeyPollConfig::default()))))
        // 시작값은 프론트가 저장된 설정으로 곧 덮어쓴다. 환경변수는 자동화 시험용(웹뷰 localStorage 없이 켜기).
        .manage(HotkeyPassthrough(AtomicBool::new(
            std::env::var("TPO_HOTKEY_PASSTHROUGH").map(|v| v == "1").unwrap_or(false),
        )))
        .invoke_handler(tauri::generate_handler![
            proc_usage,
            game_running,
            prepare_quit,
            take_unclean_exit,
            get_cursor_position,
            set_click_through,
            set_show_in_taskbar,
            get_foreground_kind,
            cursor_on_taskbar,
            overlay_foreground,
            hide_to_taskbar,
            log_msg,
            register_lookup_hotkey,
            register_toggle_hotkey,
            register_floor_hotkeys,
            set_peek_key,
            register_auto_hotkey,
            register_auto_mouse,
            register_mini_hotkey,
            register_mini_mouse,
            sidecar_missing_state,
            sidecar_blocked_state,
            sidecar_port_busy_state,
            engine_port,
            engine_diag,
            update_cache::update_download,
            update_cache::update_install_saved,
            update_cache::update_saved_version,
            update_cache::update_clear_saved,
            update_cache::update_rollback_ok,
            register_lookup_mouse,
            register_toggle_mouse,
            set_hotkey_passthrough,
            hotkey_passthrough_supported,
            unregister_all_hotkeys,
            hide_to_tray,
            recover_window_position,
            show_preview_rect,
            hide_preview_rect,
            is_portable_install,
            mark_portable_switch,
            take_portable_switch,
            find_installed_copy,
            launch_installed_copy,
            open_folder,
            resolve_install_id,
            adopt_install_id,
            build_proof::build_proof,
            build_proof::license_proof,
            exit_app,
            relaunch_as_admin,
            set_tray_lang,
            show_overlay_passive,
            topmost::set_always_top,
            topmost::raise_overlay,
            set_maximizable_keep_visible,
            unmaximize_keep_visible
        ])
        .setup(|app| {
            // 11-22 비정상 종료 계측: 앞 실행의 표시가 남았는지 보고 새 표시를 쓴다(run_marker.rs)
            let _ = unclean_prev(); // 화면이 아직 안 불렀으면 여기서 판정·새 표시(위 UNCLEAN_PREV 설명)
            // 11-19 지금 버전의 받아 둔 설치 파일은 이미 설치된 것 — 지운다(update_cache.rs)
            update_cache::clear_installed(app.handle(), env!("CARGO_PKG_VERSION"));
            start_o_key_watch(app.handle().clone());
            start_peek_watch(app.handle().clone(), app.state::<PeekKey>().0.clone());
            // Mouse-button hotkey poller — needs the AppHandle for emits and
            // shares the MouseHotkeys Arc so register_*_mouse takes effect
            // without restarting the thread.
            let mcfg = app.state::<MouseHotkeys>().0.clone();
            let kcfg = app.state::<KeyPolls>().0.clone();
            let mstop = app.state::<MouseHotkeyStop>().0.clone();
            spawn_mouse_hotkey_thread(app.handle().clone(), mcfg, kcfg, mstop);

            // Self-healing sidecar: respawns on unexpected death (see
            // spawn_and_watch_sidecar) so "Failed to fetch" recovers without
            // an app restart.
            spawn_and_watch_sidecar(app.handle().clone(), 0);

            // System tray: hidden from taskbar (skipTaskbar=true), so the
            // tray icon is the only persistent UI surface. Left-click brings
            // the price card up. Right-click opens a menu (Show / Settings / Exit).
            let show_item = MenuItem::with_id(app, "show", "표시 / Show", true, None::<&str>)?;
            let settings_item =
                MenuItem::with_id(app, "settings", "설정 / Settings", true, None::<&str>)?;
            let recover_item = MenuItem::with_id(
                app,
                "recover",
                "창 위치 복구 / Recover position",
                true,
                None::<&str>,
            )?;
            let exit_item = MenuItem::with_id(app, "exit", "종료 / Exit", true, None::<&str>)?;
            let menu = Menu::with_items(
                app,
                &[&show_item, &settings_item, &recover_item, &exit_item],
            )?;
            app.manage(TrayItems(std::sync::Mutex::new(vec![
                show_item.clone(),
                settings_item.clone(),
                recover_item.clone(),
                exit_item.clone(),
            ])));

            let _tray = TrayIconBuilder::new()
                .icon(app.default_window_icon().unwrap().clone())
                .tooltip("Tarkov Price Overlay")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "show" => {
                        if let Some(window) = app.get_webview_window("main") {
                            let _ = window.show();
                            let _ = window.set_focus();
                            reapply_taskbar(&window);
                        }
                        let _ = app.emit("tray-show", ());
                    }
                    "settings" => {
                        if let Some(window) = app.get_webview_window("main") {
                            let _ = window.show();
                            let _ = window.set_focus();
                            reapply_taskbar(&window);
                        }
                        let _ = app.emit("tray-settings", ());
                    }
                    "recover" => {
                        // Synthesize the same effect as the React-side
                        // recover button — useful when the overlay sits
                        // off-screen and the user can't reach it via the
                        // UI at all.
                        if let Err(e) = recover_window_position(app.clone()) {
                            eprintln!("[tray] recover failed: {e}");
                        }
                    }
                    "exit" => {
                        // 11-03: 바로 끝내지 않고 JS 에 먼저 알린다 — 받아 둔 업데이트가
                        // 있으면 JS 가 설치를 띄운 뒤 exit_app 을 부른다. 웹뷰가 먹통이면
                        // 8초 뒤 여기서 강제 종료(안전장치).
                        let _ = app.emit("tray-exit", ());
                        let app2 = app.clone();
                        std::thread::spawn(move || {
                            std::thread::sleep(std::time::Duration::from_secs(8));
                            println!("[tray] exit fallback after 8s");
                            exit_app(app2);
                        });
                    }
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        let app = tray.app_handle();
                        if let Some(window) = app.get_webview_window("main") {
                            let _ = window.show();
                            let _ = window.set_focus();
                            reapply_taskbar(&window);
                        }
                        let _ = app.emit("tray-show", ());
                    }
                })
                .build(app)?;

            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application");

    app.run(|app_handle, event| match event {
        // OS-level close (Alt+F4, last-window-closed, etc.) — if the user
        // hasn't actually picked tray "Exit", hide to tray and notify
        // instead of quitting.
        RunEvent::ExitRequested { api, .. } => {
            let quitting = app_handle
                .try_state::<IsQuitting>()
                .map(|s| s.0.load(Ordering::SeqCst))
                .unwrap_or(false);
            if !quitting {
                api.prevent_exit();
                if let Some(window) = app_handle.get_webview_window("main") {
                    hide_window_hard(&window); // 11-17 hide_to_tray 와 같은 이유
                }
                // Hide preview rectangles too (same reason as hide_to_tray:
                // they're independent windows that survive main-window hide).
                for label in ["preview-primary", "preview-ground", "preview-anchor", "minimap"] {
                    if let Some(w) = app_handle.get_webview_window(label) {
                        hide_window_hard(&w);
                    }
                }
                notify_minimized_to_tray(app_handle);
            }
        }
        RunEvent::Exit => {
            run_marker::end();
            if let Some(state) = app_handle.try_state::<MouseHotkeyStop>() {
                state.0.store(true, Ordering::SeqCst);
            }
            if let Some(state) = app_handle.try_state::<SidecarChild>() {
                if let Some(child) = state.0.lock().unwrap().take() {
                    let _ = child.kill();
                    println!("[sidecar] killed on app exit");
                }
            }
        }
        _ => {}
    });
}

#[cfg(all(test, windows))]
mod proc_usage_tests {
    // 11-10: 자원 사용량 명령이 실제 숫자를 돌려주는지(시험 프로세스 자신이 '앱' 쪽으로 잡혀야 한다)
    #[test]
    fn proc_usage_reports_self() {
        let v = super::proc_usage_windows();
        assert!(v["procs"].as_u64().unwrap_or(0) >= 1, "{v}");
        assert!(v["app_mem_mb"].as_u64().unwrap_or(0) > 0, "{v}");
        println!("proc_usage = {v}");
    }
}

#[cfg(test)]
mod sidecar_port_tests {
    use super::{choose_port, port_bit, sidecar_err_tag};

    // 11-23 점검: Windows 예약 포트 범위(Hyper-V·WSL)에 걸리면 uvicorn 이 10013 으로 실패한다 — 이것도 bind_ 로 잡혀야 다음 후보로 넘어간다
    #[test]
    fn excluded_range_bind_error_is_tagged() {
        let line = "ERROR:    [Errno 10013] error while attempting to bind on address ('127.0.0.1', 8765): 액세스 권한에 의해 숨겨진 소켓에 액세스를 시도했습니다";
        assert_eq!(sidecar_err_tag(line), Some("bind_10013".into()));
    }

    #[test]
    fn failed_ports_go_last() {
        let all = [8765, 18765, 28765];
        assert_eq!(choose_port(&all, 0), Some(8765));
        assert_eq!(choose_port(&all, port_bit(8765)), Some(18765));
        assert_eq!(choose_port(&all, port_bit(8765) | port_bit(18765)), Some(28765));
        // 모두 못 붙었던 포트면 첫 후보라도 다시(간격 두고 재시도하는 쪽에서 쓴다)
        assert_eq!(choose_port(&all, port_bit(8765) | port_bit(18765) | port_bit(28765)), Some(8765));
        // 다른 프로그램이 잡은 포트는 이미 빠진 목록이 들어온다
        assert_eq!(choose_port(&[18765, 28765], port_bit(18765)), Some(28765));
        assert_eq!(choose_port(&[], 0), None);
        assert_eq!(port_bit(1234), 0);
    }
}

#[cfg(test)]
mod sidecar_err_tag_tests {
    use super::sidecar_err_tag;

    #[test]
    fn python_exception_name_and_number_only() {
        assert_eq!(sidecar_err_tag("OSError: [WinError 10048] 각 소켓 주소는 하나만 사용할 수 있습니다"), Some("OSError_10048".into()));
        assert_eq!(sidecar_err_tag("PermissionError: [Errno 13] Permission denied: 'C:\\Users\\홍길동\\AppData\\x.json'"), Some("PermissionError_13".into()));
        assert_eq!(sidecar_err_tag("ModuleNotFoundError: No module named 'cv2'"), Some("ModuleNotFoundError".into()));
        assert_eq!(sidecar_err_tag("torch.cuda.OutOfMemoryError: CUDA out of memory"), Some("OutOfMemoryError".into()));
        assert_eq!(sidecar_err_tag("MemoryError"), Some("MemoryError".into()));
    }

    #[test]
    fn uvicorn_bind_error() {
        assert_eq!(
            sidecar_err_tag("ERROR:    [Errno 10048] error while attempting to bind on address ('127.0.0.1', 8765): 각 소켓 주소는"),
            Some("bind_10048".into())
        );
    }

    #[test]
    fn not_an_error_line() {
        assert_eq!(sidecar_err_tag("INFO:     127.0.0.1:1 - \"GET /health HTTP/1.1\" 200 OK"), None);
        assert_eq!(sidecar_err_tag("  File \"C:\\Users\\someone\\main.py\", line 3, in <module>"), None);
        assert_eq!(sidecar_err_tag("Traceback (most recent call last):"), None);
        assert_eq!(sidecar_err_tag(""), None);
    }
}

#[cfg(test)]
mod floor_hotkey_tests {
    use super::parse_accel;

    // 11-29 설정 › 지도 층 바꾸기 단축키의 선택지(App.tsx FLOOR_HOTKEYS)가 모두 읽히고 위·아래가 서로 다른 키인지
    #[test]
    fn floor_hotkey_choices_parse() {
        for (up, down) in [("Ctrl+PageUp", "Ctrl+PageDown"), ("Ctrl+NumpadAdd", "Ctrl+NumpadSubtract"), ("Alt+PageUp", "Alt+PageDown")] {
            let u = parse_accel(up).unwrap_or_else(|e| panic!("{up}: {e}"));
            let d = parse_accel(down).unwrap_or_else(|e| panic!("{down}: {e}"));
            assert_ne!(u, d, "{up} / {down}");
            assert_ne!(u, parse_accel("F2").unwrap());
            assert_ne!(u, parse_accel("Shift+F2").unwrap());
        }
    }
}

#[cfg(test)]
mod illins_tests {
    use super::*;

    /// 12-06 통계에 찍힌 종료 코드(-1073741795)가 0xC000001D 와 같고, 이 PC(AVX2 있음)에선 cpuok 꼬리표
    #[test]
    fn illegal_instruction_code_and_cpu_tag() {
        assert_eq!(STATUS_ILLEGAL_INSTRUCTION, -1073741795);
        let tag = cpu_feature_tag();
        assert!(tag.starts_with("ILLINS_"), "{tag}");
        // 화면(App.tsx)이 '|' 뒤 꼬리표를 [A-Za-z0-9_] 로 걸러 40자까지 담는다 — 그 안에 들어가야 한다
        assert!(tag.len() <= 40 && tag.chars().all(|c| c.is_ascii_alphanumeric() || c == '_'), "{tag}");
        if std::arch::is_x86_feature_detected!("avx2") && std::arch::is_x86_feature_detected!("fma") && std::arch::is_x86_feature_detected!("sse4.2") {
            assert_eq!(tag, "ILLINS_cpuok");
        }
        assert_eq!(SAFE_CPU_ENV.len(), 4);
    }

    /// 안전 모드 표시 파일: 30일 안이면 유효, 지났거나 깨졌으면 무효
    #[test]
    fn safe_cpu_marker_expiry() {
        let now = 1_800_000_000u64;
        assert!(safe_cpu_still_valid(&now.to_string(), now));
        assert!(safe_cpu_still_valid(&(now - 29 * 24 * 3600).to_string(), now));
        assert!(!safe_cpu_still_valid(&(now - 31 * 24 * 3600).to_string(), now));
        assert!(!safe_cpu_still_valid("garbage", now));
        assert!(!safe_cpu_still_valid("", now));
        assert!(safe_cpu_still_valid(&format!("{now}{}{}", char::from(13), char::from(10)), now)); // 끝에 CRLF
    }
}
