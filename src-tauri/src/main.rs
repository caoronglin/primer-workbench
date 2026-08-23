// Prevents additional console window on Windows in release, DO NOT REMOVE
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::TcpStream;
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};
use tauri::{
    menu::{Menu, MenuItem, PredefinedMenuItem, Submenu},
    Manager,
};

/// Application state: handle to the Python backend child process and its port.
struct BackendHandle {
    #[allow(dead_code)]
    child: Child,
    port: u16,
}

// Tauri is intentionally a thin shell. All scientific and business operations
// go through the loopback FastAPI service so Web, portable, Docker, and desktop
// share one authoritative computation path.

// ---- Backend lifecycle ----------------------------------------------------

fn wait_for_port(port: u16, timeout: Duration) -> bool {
    let start = Instant::now();
    while start.elapsed() < timeout {
        if TcpStream::connect(("127.0.0.1", port)).is_ok() {
            return true;
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    false
}

/// Find a free TCP port by asking the OS for one (bind to port 0 then release).
fn find_free_port() -> std::io::Result<u16> {
    std::net::TcpListener::bind("127.0.0.1:0")?
        .local_addr()
        .map(|addr| addr.port())
}

#[cfg(target_os = "windows")]
const BACKEND_BIN: &str = "primer-backend.exe";
#[cfg(not(target_os = "windows"))]
const BACKEND_BIN: &str = "primer-backend";

fn spawn_backend(app: &tauri::AppHandle) -> std::io::Result<(Child, u16)> {
    let port = find_free_port()?;
    let resource_dir = match app.path().resource_dir() {
        Ok(dir) => Some(dir),
        Err(err) => {
            eprintln!("unable to resolve resource directory: {err}");
            None
        }
    };
    let bin_path = if let Some(dir) = resource_dir {
        // Tauri externalBin places target-suffixed sidecars in `binaries/`.
        let binaries = dir.join("binaries");
        let mut candidates = vec![binaries.join(BACKEND_BIN), dir.join(BACKEND_BIN)];
        if let Ok(entries) = std::fs::read_dir(&binaries) {
            for entry in entries.flatten() {
                let name = entry.file_name().to_string_lossy().to_string();
                if name.starts_with(BACKEND_BIN.trim_end_matches(".exe")) {
                    candidates.push(entry.path());
                }
            }
        }
        candidates
            .into_iter()
            .find(|p| p.exists())
            .unwrap_or_else(|| dir.join(BACKEND_BIN))
    } else {
        // Dev fallback — expect primer-backend on PATH, or fall back to running
        // python module directly during `tauri dev`.
        let dev_bin = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("binaries")
            .join(BACKEND_BIN);
        if dev_bin.exists() {
            dev_bin
        } else {
            std::path::PathBuf::from(BACKEND_BIN)
        }
    };

    let child = if bin_path.exists() {
        Command::new(bin_path)
            .env("PRIMER_PORT", port.to_string())
            .env("PRIMER_HOST", "127.0.0.1")
            .env(
                "PRIMER_DATA_DIR",
                app.path()
                    .app_data_dir()
                    .unwrap_or_else(|_| dirs_next_fallback()),
            )
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()?
    } else {
        // Dev / from-source path: run via python -m primer3.web
        Command::new("python3")
            .arg("-m")
            .arg("primer3.web")
            .env("PRIMER_PORT", port.to_string())
            .env("PRIMER_HOST", "127.0.0.1")
            .current_dir(
                std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
                    .parent()
                    .unwrap(),
            )
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()?
    };
    Ok((child, port))
}

fn dirs_next_fallback() -> std::path::PathBuf {
    // Simplified fallback if tauri's app_data_dir fails (shouldn't happen).
    std::env::temp_dir().join("primer3-workbench")
}

// ---- App entry ------------------------------------------------------------

fn main() {
    tauri::Builder::default()
        .setup(|app| {
            // Build native menu
            let file = Submenu::new(app, "File", true)?;
            let open =
                MenuItem::with_id(app, "open-fasta", "Open FASTA…", true, Some("CmdOrCtrl+O"))?;
            let quit = PredefinedMenuItem::quit(app, Some("Quit"))?;
            file.append(&open)?;
            file.append(&PredefinedMenuItem::separator(app)?)?;
            file.append(&quit)?;

            let help = Submenu::new(app, "Help", true)?;
            let about = MenuItem::with_id(app, "about", "About Primer3 Workbench", true, None)?;
            help.append(&about)?;

            let menu = Menu::new(app)?;
            menu.append(&file)?;
            menu.append(&help)?;
            app.set_menu(menu)?;

            // Spawn Python backend and wait for it to be ready
            let (child, port) = spawn_backend(app.handle())?;
            let mut child = child;
            if !wait_for_port(port, Duration::from_secs(30)) {
                let _ = child.kill();
                let _ = child.wait();
                return Err(tauri::Error::Anyhow(anyhow::anyhow!(
                    "primer-backend did not become ready on port {}",
                    port
                )));
            }
            // Prepare the webview before registering state. Any failure here
            // must reap the sidecar so setup cannot leak a child process.
            let cleanup = |mut child: Child, error: anyhow::Error| -> tauri::Result<()> {
                let _ = child.kill();
                let _ = child.wait();
                Err(tauri::Error::Anyhow(error))
            };
            let win = match app.get_webview_window("main") {
                Some(win) => win,
                None => return cleanup(child, anyhow::anyhow!("main window unavailable")),
            };
            let api_base = format!("http://127.0.0.1:{}", port);
            if let Err(error) = win.eval(&format!("window.__PRIMER_API_BASE__ = {:?};", api_base)) {
                return cleanup(child, error.into());
            }
            if let Err(error) = win.show() {
                return cleanup(child, error.into());
            }
            // Only expose the child through managed state after every startup
            // operation has succeeded.
            app.manage(BackendHandle { child, port });
            Ok(())
        })
        .on_menu_event(|app, event| {
            match event.id().as_ref() {
                "open-fasta" => {
                    // Open a file dialog and tell the frontend via event
                    if let Some(win) = app.get_webview_window("main") {
                        let _ = win.emit("menu://open-fasta", ());
                    }
                }
                "about" => {
                    if let Some(win) = app.get_webview_window("main") {
                        let _ = win.emit("menu://about", ());
                    }
                }
                _ => {}
            }
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { .. } = event {
                // Kill Python backend when window closes
                if let Some(h) = window.try_state::<BackendHandle>() {
                    let mut guard = h;
                    let bh: &mut BackendHandle = &mut guard;
                    let _ = bh.child.kill();
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
