use std::path::PathBuf;
use std::process::ExitCode;
use uda_core::broker::{commit_staged_file, CommitRequest};
use uda_core::filesystem::{create_workspace, list_workspace_files};
use uda_core::security::resolve_safe_path;
use uda_core::snapshots::{create_snapshot, restore_snapshot};

fn print_err(msg: &str) -> ExitCode {
    eprintln!("{}", serde_json::json!({ "ok": false, "error": msg }));
    ExitCode::from(1)
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().collect();
    if args.len() < 2 {
        return print_err("usage: uda-broker <init-workspace|list|verify-path|snapshot|restore|commit> ...");
    }

    match args[1].as_str() {
        "init-workspace" => {
            if args.len() < 3 {
                return print_err("usage: uda-broker init-workspace <root>");
            }
            match create_workspace(&PathBuf::from(&args[2]), args.get(3).map(String::as_str)) {
                Ok(info) => {
                    println!("{}", serde_json::to_string_pretty(&info).unwrap());
                    ExitCode::SUCCESS
                }
                Err(e) => print_err(&e.to_string()),
            }
        }
        "list" => {
            if args.len() < 3 {
                return print_err("usage: uda-broker list <workspace_root>");
            }
            match list_workspace_files(&PathBuf::from(&args[2])) {
                Ok(files) => {
                    println!("{}", serde_json::to_string_pretty(&files).unwrap());
                    ExitCode::SUCCESS
                }
                Err(e) => print_err(&e.to_string()),
            }
        }
        "verify-path" => {
            if args.len() < 4 {
                return print_err("usage: uda-broker verify-path <workspace_root> <target_path>");
            }
            match resolve_safe_path(&PathBuf::from(&args[2]), &PathBuf::from(&args[3]), false) {
                Ok(p) => {
                    println!("{}", serde_json::json!({ "ok": true, "resolved": p.display().to_string() }));
                    ExitCode::SUCCESS
                }
                Err(e) => print_err(&e.to_string()),
            }
        }
        "snapshot" => {
            if args.len() < 4 {
                return print_err("usage: uda-broker snapshot <workspace_root> <target_path> [task_id]");
            }
            match create_snapshot(
                &PathBuf::from(&args[2]),
                &PathBuf::from(&args[3]),
                args.get(4).map(String::as_str),
            ) {
                Ok(rec) => {
                    println!("{}", serde_json::to_string_pretty(&rec).unwrap());
                    ExitCode::SUCCESS
                }
                Err(e) => print_err(&e.to_string()),
            }
        }
        "restore" => {
            if args.len() < 4 {
                return print_err("usage: uda-broker restore <workspace_root> <snapshot_id>");
            }
            match restore_snapshot(&PathBuf::from(&args[2]), &args[3]) {
                Ok(res) => {
                    println!("{}", serde_json::to_string_pretty(&res).unwrap());
                    ExitCode::SUCCESS
                }
                Err(e) => print_err(&e.to_string()),
            }
        }
        "commit" => {
            if args.len() < 3 {
                return print_err("usage: uda-broker commit <commit_request.json>");
            }
            let raw = match std::fs::read_to_string(&args[2]) {
                Ok(s) => s,
                Err(e) => return print_err(&e.to_string()),
            };
            let req: CommitRequest = match serde_json::from_str(&raw) {
                Ok(r) => r,
                Err(e) => return print_err(&e.to_string()),
            };
            match commit_staged_file(&req) {
                Ok(res) => {
                    println!("{}", serde_json::to_string_pretty(&res).unwrap());
                    ExitCode::SUCCESS
                }
                Err(e) => print_err(&e.to_string()),
            }
        }
        other => print_err(&format!("unknown subcommand: {other}")),
    }
}
