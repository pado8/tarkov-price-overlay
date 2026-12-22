//! 11-19 받아 둔 업데이트 설치 파일을 디스크에 둔다.
//!
//! 업데이터 플러그인의 `download` 는 받은 설치 파일(약 291MB)을 메모리에만 두고, 앱을 다시 켜면 '다음 실행 설치'가
//! 같은 파일을 처음부터 다시 받았다(통계: 1.3.1 이상 14일 재다운로드 약 87건). 여기서는 받은 파일을 앱 데이터 폴더
//! `updates\setup-<버전>.bin` 에 두고, 설치 직전과 다음 실행 때 같은 공개 키로 서명을 다시 검증한 뒤에만 설치한다.
//! 플러그인의 `install` 은 서명을 검증하지 않으므로(검증은 `download` 안에서만) 이 검증을 빼면 안 된다.
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use base64::Engine;
use serde::Serialize;
use tauri::{AppHandle, Emitter, Manager};
use tauri_plugin_updater::{Update, UpdaterExt};

/// 이번 실행에서 받아 둔(또는 디스크 파일을 검증한) 업데이트 — 설치 때 서명·설치 프로그램 실행에 쓴다.
#[derive(Default)]
pub struct SavedUpdate(pub Mutex<Option<Update>>);

fn dir(app: &AppHandle) -> Result<PathBuf, String> {
    let d = app.path().app_local_data_dir().map_err(|e| e.to_string())?.join("updates");
    std::fs::create_dir_all(&d).map_err(|e| e.to_string())?;
    Ok(d)
}

fn valid_version(v: &str) -> bool {
    !v.is_empty() && v.len() <= 32 && v.chars().all(|c| c.is_ascii_alphanumeric() || c == '.' || c == '-')
}

fn file_for(app: &AppHandle, version: &str) -> Result<PathBuf, String> {
    if !valid_version(version) {
        return Err("bad_version".into());
    }
    Ok(dir(app)?.join(format!("setup-{version}.bin")))
}

fn pubkey(app: &AppHandle) -> Result<String, String> {
    app.config()
        .plugins
        .0
        .get("updater")
        .and_then(|u| u.get("pubkey"))
        .and_then(|v| v.as_str())
        .map(str::to_owned)
        .ok_or_else(|| "no_pubkey".to_string())
}

/// 플러그인 verify_signature 와 같은 검증(minisign, 공개 키·서명 모두 base64 로 감싼 글).
pub fn verify(data: &[u8], signature_b64: &str, pubkey_b64: &str) -> Result<(), String> {
    let unwrap = |s: &str| -> Result<String, String> {
        let raw = base64::engine::general_purpose::STANDARD.decode(s).map_err(|e| format!("sig: {e}"))?;
        String::from_utf8(raw).map_err(|e| format!("sig: {e}"))
    };
    let key = minisign_verify::PublicKey::decode(&unwrap(pubkey_b64)?).map_err(|e| format!("sig: {e}"))?;
    let sig = minisign_verify::Signature::decode(&unwrap(signature_b64)?).map_err(|e| format!("sig: {e}"))?;
    key.verify(data, &sig, true).map_err(|e| format!("sig: {e}"))
}

/// 12-19 주말 점검 app-074(사용자 '판단 항목 추천대로'): minisign 서명은 파일만 보증하고 버전은 보증하지 않아, 배포 저장소가 뚫리면
/// latest.json 의 version 만 높이고 옛 정식 설치 파일+옛 서명을 걸어 낮은 판을 깔게 할 수 있었다(실험: 9.9.9 + 1.3.9 파일 통과).
/// 서명의 trusted comment(전역 서명으로 보호 — 바꾸면 검증 실패)는 'timestamp:…<탭>file:Tarkov Price Overlay_<버전>_x64-setup.exe'
/// 라서 그 버전을 꺼내 대조한다. 형식을 못 알아보면 None(이름 형식이 바뀌어도 업데이트가 막히지 않게 — 그때는 대조를 건너뜀).
pub fn signed_file_version(trusted_comment: &str) -> Option<String> {
    let file = trusted_comment.split('\t').find_map(|p| p.trim().strip_prefix("file:"))?;
    let stem = file.strip_suffix("_x64-setup.exe")?;
    let v = stem.rsplit('_').next()?;
    (valid_version(v) && v.starts_with(|c: char| c.is_ascii_digit())).then(|| v.to_string())
}

/// 서명 글(base64)의 trusted comment 버전이 version 과 다르면 Err. 서명 자체 검증은 verify 가 한다.
pub fn check_signed_version(signature_b64: &str, version: &str) -> Result<(), String> {
    let raw = base64::engine::general_purpose::STANDARD.decode(signature_b64).map_err(|e| format!("sig: {e}"))?;
    let text = String::from_utf8(raw).map_err(|e| format!("sig: {e}"))?;
    let sig = minisign_verify::Signature::decode(&text).map_err(|e| format!("sig: {e}"))?;
    match signed_file_version(sig.trusted_comment()) {
        Some(v) if v != version => Err(format!("sig: version_mismatch signed={v} offered={version}")),
        _ => Ok(()),
    }
}

/// 되돌리기 허가 글(1.4.3) — 배포 서명 키로 이 글에 서명한 것만 낮은 버전 설치를 허락한다. scripts/release-rollback.ps1 이 같은 글을 만든다.
/// from 이 들어 있어 다른 버전을 쓰는 사람에게 옮겨 쓸 수 없다.
pub fn rollback_text(from: &str, to: &str) -> String {
    format!("tpo-rollback\nfrom={from}\nto={to}\n")
}

/// latest.json 의 rollback 목록에서 from → to 허가를 찾아 서명을 확인한다. 없거나 틀리면 Err(낮은 버전은 설치하지 않음).
pub fn check_rollback(raw: &serde_json::Value, from: &str, to: &str, pubkey_b64: &str) -> Result<(), String> {
    let sig = raw
        .get("rollback")
        .and_then(|r| r.as_array())
        .into_iter()
        .flatten()
        .filter(|x| x.get("from").and_then(|v| v.as_str()) == Some(from) && x.get("to").and_then(|v| v.as_str()) == Some(to))
        .find_map(|x| x.get("sig").and_then(|v| v.as_str()))
        .ok_or_else(|| "rollback_not_allowed".to_string())?;
    verify(rollback_text(from, to).as_bytes(), sig, pubkey_b64)
}

/// 되돌리기 배너를 띄우기 전에 허가 서명을 확인한다(가짜 안내가 뜨지 않게). 설치 때 update_download 가 다시 확인한다.
#[tauri::command]
pub fn update_rollback_ok(app: AppHandle, to: String, sig: String) -> bool {
    let from = env!("CARGO_PKG_VERSION");
    pubkey(&app).and_then(|k| verify(rollback_text(from, &to).as_bytes(), &sig, &k)).is_ok()
}

/// keep 버전 파일만 남기고 지운다(None 이면 전부).
fn clear_except(app: &AppHandle, keep: Option<&str>) {
    let Ok(d) = dir(app) else { return };
    let keep_name = keep.map(|v| format!("setup-{v}.bin"));
    if let Ok(rd) = std::fs::read_dir(&d) {
        for e in rd.flatten() {
            let name = e.file_name().to_string_lossy().to_string();
            if keep_name.as_deref() != Some(name.as_str()) {
                let _ = std::fs::remove_file(e.path());
            }
        }
    }
}

/// 앱 시작 때: 지금 실행 중인 버전의 파일은 이미 설치된 것이라 지운다.
pub fn clear_installed(app: &AppHandle, current_version: &str) {
    if let Ok(p) = file_for(app, current_version) {
        let _ = std::fs::remove_file(p);
    }
}

#[derive(Serialize, Clone)]
struct Progress {
    d: u64,
    t: Option<u64>,
}

/// version 업데이트를 받아 디스크에 둔다. 같은 버전 파일이 이미 있고 지금 서명과 맞으면 다시 받지 않는다.
/// 돌려주는 값: true = 새로 받음, false = 디스크 파일을 다시 검증해 씀. 진행률은 'update-progress' 이벤트.
#[tauri::command]
pub async fn update_download(app: AppHandle, version: String) -> Result<bool, String> {
    // 12-18 주말 점검 6차 ④: 플러그인 기본은 시간 제한 없음(reqwest timeout·read_timeout None) — 연결만 잡고 응답을 안 주는
    // 서버(프록시·백신)면 확인·받기가 끝나지 않아 그 실행 동안 업데이트가 전부 멈췄다. 전체 시간 제한은 느린 회선의 291MB 받기를
    // 끊으니 '연결 15초 · 아무것도 안 오는 60초'만. configure_client 는 받은 Update 에도 그대로 넘어가 설치 파일 받기까지 적용된다.
    // 1.4.3 되돌리기: 낮은 버전도 일단 받아 보고(비교 함수), 낮으면 서명된 허가가 있을 때만 이어 간다.
    let lower = Arc::new(AtomicBool::new(false));
    let seen = lower.clone();
    let upd = app
        .updater_builder()
        .version_comparator(move |cur, rel| {
            seen.store(rel.version < cur, Ordering::Relaxed);
            rel.version != cur
        })
        .configure_client(|c| c.connect_timeout(Duration::from_secs(15)).read_timeout(Duration::from_secs(60)))
        .build()
        .map_err(|e| e.to_string())?
        .check()
        .await
        .map_err(|e| e.to_string())?
        .ok_or_else(|| "no_update".to_string())?;
    if upd.version != version {
        return Err(format!("version_changed:{}", upd.version));
    }
    check_signed_version(&upd.signature, &upd.version)?; // 12-19 app-074 — 받기 전에(291MB 를 헛받지 않게)
    let path = file_for(&app, &upd.version)?;
    let key = pubkey(&app)?;
    if lower.load(Ordering::Relaxed) {
        check_rollback(&upd.raw_json, &upd.current_version, &upd.version, &key)?;
        println!("[update] rollback {} -> {} allowed by signature", upd.current_version, upd.version);
    }
    let mut fresh = true;
    if let Ok(bytes) = std::fs::read(&path) {
        if verify(&bytes, &upd.signature, &key).is_ok() {
            fresh = false;
            println!("[update] {} already on disk - signature ok, not downloading again", upd.version);
        } else {
            eprintln!("[update] {} on disk failed the signature check - downloading again", upd.version);
            let _ = std::fs::remove_file(&path);
        }
    }
    if fresh {
        let mut got: u64 = 0;
        let mut last_pct = u64::MAX;
        let tx = app.clone();
        // download 가 받는 동안 서명까지 검증한다(실패하면 Err — 파일을 남기지 않는다)
        let bytes = upd
            .download(
                move |n, total| {
                    got += n as u64;
                    let pct = total.map(|t| got * 100 / t.max(1)).unwrap_or(0);
                    if pct != last_pct {
                        last_pct = pct;
                        let _ = tx.emit("update-progress", Progress { d: got, t: total });
                    }
                },
                || {},
            )
            .await
            .map_err(|e| e.to_string())?;
        let tmp = path.with_extension("part");
        std::fs::write(&tmp, &bytes).map_err(|e| e.to_string())?;
        let _ = std::fs::remove_file(&path);
        std::fs::rename(&tmp, &path).map_err(|e| e.to_string())?;
        println!("[update] {} saved to disk ({} bytes)", upd.version, bytes.len());
    }
    clear_except(&app, Some(&upd.version));
    *app.state::<SavedUpdate>().0.lock().unwrap() = Some(upd);
    Ok(fresh)
}

/// 받아 둔 파일로 설치한다(서명을 다시 검증한 뒤). 설치 프로그램을 띄우고 앱은 플러그인이 끝낸다.
#[tauri::command]
pub fn update_install_saved(app: AppHandle) -> Result<(), String> {
    let upd = app
        .state::<SavedUpdate>()
        .0
        .lock()
        .unwrap()
        .clone()
        .ok_or_else(|| "not_downloaded".to_string())?;
    let path = file_for(&app, &upd.version)?;
    let bytes = std::fs::read(&path).map_err(|e| e.to_string())?;
    verify(&bytes, &upd.signature, &pubkey(&app)?)?;
    check_signed_version(&upd.signature, &upd.version)?; // 12-19 app-074
    println!("[update] installing {} from disk", upd.version);
    upd.install(bytes).map_err(|e| e.to_string())
}

/// 디스크에 받아 둔 업데이트 버전(없으면 None) — 다음 실행 때 다시 받지 않고 설치할지 판단용.
#[tauri::command]
pub fn update_saved_version(app: AppHandle) -> Option<String> {
    let d = dir(&app).ok()?;
    std::fs::read_dir(d).ok()?.flatten().find_map(|e| {
        let name = e.file_name().to_string_lossy().to_string();
        let v = name.strip_prefix("setup-")?.strip_suffix(".bin")?.to_string();
        valid_version(&v).then_some(v)
    })
}

/// 새 버전이 없다고 확인됐을 때 등 — 받아 둔 파일을 모두 지운다.
#[tauri::command]
pub fn update_clear_saved(app: AppHandle) {
    clear_except(&app, None);
    *app.state::<SavedUpdate>().0.lock().unwrap() = None;
}

#[cfg(test)]
mod tests {
    use super::verify;

    #[test]
    fn signed_file_version_reads_trusted_comment() {
        use super::signed_file_version as f;
        // 실제 1.4.0 서명의 trusted comment 모양
        assert_eq!(f("timestamp:1797302221\tfile:Tarkov Price Overlay_1.4.0_x64-setup.exe").as_deref(), Some("1.4.0"));
        assert_eq!(f("timestamp:1\tfile:Tarkov Price Overlay_1.4.1-rc1_x64-setup.exe").as_deref(), Some("1.4.1-rc1"));
        // 형식을 못 알아보면 None(대조 건너뜀 — 업데이트를 막지 않음)
        assert_eq!(f("timestamp:1"), None);
        assert_eq!(f("timestamp:1\tfile:setup.msi"), None);
        assert_eq!(f("timestamp:1\tfile:Tarkov Price Overlay_latest_x64-setup.exe"), None);
    }

    /// 실제 릴리즈 서명으로(빌드 폴더에 있을 때만): 같은 버전은 통과, 다른 버전으로 내밀면 거부.
    #[test]
    fn check_signed_version_real_sig() {
        let dir = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("target/release/bundle/nsis");
        let p = dir.join("Tarkov Price Overlay_1.4.0_x64-setup.exe.sig");
        let Ok(sig) = std::fs::read_to_string(&p) else {
            eprintln!("skip: {} not found", p.display());
            return;
        };
        assert!(super::check_signed_version(sig.trim(), "1.4.0").is_ok());
        assert!(super::check_signed_version(sig.trim(), "9.9.9").unwrap_err().contains("version_mismatch"));
    }

    /// 되돌리기 허가 — 시험용 키로 만든 진짜 서명(tests/fixtures/rollback.json). from·to 를 바꾸거나 다른 키면 거부.
    #[test]
    fn rollback_needs_matching_signature() {
        use super::{check_rollback as c, rollback_text};
        let fx: serde_json::Value = serde_json::from_str(include_str!("../../tests/fixtures/rollback.json")).unwrap();
        let key = fx["pubkey"].as_str().unwrap();
        assert_eq!(rollback_text("1.4.3", "1.4.2"), "tpo-rollback\nfrom=1.4.3\nto=1.4.2\n");
        assert!(c(&fx, "1.4.3", "1.4.2", key).is_ok());
        assert_eq!(c(&fx, "1.4.4", "1.4.2", key).unwrap_err(), "rollback_not_allowed");
        assert_eq!(c(&serde_json::json!({}), "1.4.3", "1.4.2", key).unwrap_err(), "rollback_not_allowed");
        // 남의 허가 서명을 다른 버전에 옮겨 붙임
        let sig = fx["rollback"][0]["sig"].as_str().unwrap();
        let moved = serde_json::json!({ "rollback": [{ "from": "1.4.4", "to": "1.3.0", "sig": sig }] });
        assert!(c(&moved, "1.4.4", "1.3.0", key).unwrap_err().starts_with("sig:"));
        // 앱에 든 진짜 공개 키로는 시험용 서명이 통하지 않는다
        let conf: serde_json::Value = serde_json::from_str(include_str!("../tauri.conf.json")).unwrap();
        assert!(c(&fx, "1.4.3", "1.4.2", conf["plugins"]["updater"]["pubkey"].as_str().unwrap()).is_err());
    }

    /// 실제 릴리즈 설치 파일·서명으로(빌드 폴더에 있을 때만): 그대로면 통과, 다른 버전 서명·1바이트 변조는 거부.
    #[test]
    fn verify_real_release_installer() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let dir = root.join("target/release/bundle/nsis");
        let exe = dir.join("Tarkov Price Overlay_1.3.4_x64-setup.exe");
        let other = dir.join("Tarkov Price Overlay_1.3.3_x64-setup.exe.sig");
        if !exe.exists() || !other.exists() {
            eprintln!("skip: release installer not in {}", dir.display());
            return;
        }
        let conf: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(root.join("tauri.conf.json")).unwrap()).unwrap();
        let key = conf["plugins"]["updater"]["pubkey"].as_str().unwrap();
        let sig = std::fs::read_to_string(exe.with_extension("exe.sig")).unwrap();
        let mut data = std::fs::read(&exe).unwrap();
        assert!(verify(&data, sig.trim(), key).is_ok(), "genuine installer must verify");
        let sig_other = std::fs::read_to_string(&other).unwrap();
        assert!(verify(&data, sig_other.trim(), key).is_err(), "another version's signature must fail");
        data[4096] ^= 1;
        assert!(verify(&data, sig.trim(), key).is_err(), "one flipped byte must fail");
        assert!(verify(b"x", "not base64!", key).is_err());
    }
}
