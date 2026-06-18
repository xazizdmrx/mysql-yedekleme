import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path


DEFAULT_CONFIG_PATH = "config.json"
STATE_FILE_NAME = ".backup_state.json"
SYSTEM_DATABASES = {"information_schema", "mysql", "performance_schema", "sys"}
ProgressCallback = callable


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def write_json(path: Path, data: dict) -> None:
    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_filename(value: str) -> str:
    safe_value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .")
    return safe_value or "unnamed"


def quote_identifier(value: str) -> str:
    return f"`{value.replace('`', '``')}`"


def require_config(config: dict, key: str) -> str:
    value = str(config.get(key, "")).strip()
    if not value:
        raise ValueError(f"config.json icinde '{key}' alani zorunlu.")
    return value


def find_common_mysql_tool(executable_name: str) -> str | None:
    search_roots = [
        Path(os.environ.get("ProgramFiles", "")),
        Path(os.environ.get("ProgramFiles(x86)", "")),
        Path("C:/xampp/mysql/bin"),
        Path("C:/laragon/bin/mysql"),
    ]

    candidates: list[Path] = []
    for root in search_roots:
        if not str(root) or not root.exists():
            continue

        if root.name.lower() == "bin":
            candidates.append(root / executable_name)
        else:
            candidates.extend(root.glob(f"MySQL/MySQL Server */bin/{executable_name}"))
            candidates.extend(root.glob(f"mysql-*/bin/{executable_name}"))

    for candidate in sorted(candidates, reverse=True):
        if candidate.exists():
            return str(candidate)

    return None


def resolve_tool(config: dict, config_key: str, executable_name: str) -> str:
    configured_path = str(config.get(config_key, "")).strip()
    if configured_path:
        return configured_path

    discovered_path = shutil.which(executable_name)
    if discovered_path:
        return discovered_path

    if config_key == "mysql_path":
        mysqldump_path = str(config.get("mysqldump_path", "")).strip()
        if mysqldump_path:
            sibling_path = Path(mysqldump_path).with_name(executable_name)
            if sibling_path.exists():
                return str(sibling_path)

    common_path = find_common_mysql_tool(executable_name)
    if common_path:
        return common_path

    raise FileNotFoundError(
        f"{executable_name} bulunamadi. MySQL bin klasorunu PATH'e ekleyin veya "
        f"config.json icinde ilgili path alanini doldurun."
    )


def mysql_env(config: dict) -> dict[str, str]:
    env = os.environ.copy()
    password = str(config.get("password", ""))
    if password:
        # Sifreyi komut satirina yazmamak icin MySQL araclarinin destekledigi env degiskenini kullanir.
        env["MYSQL_PWD"] = password
    return env


def connection_args(config: dict) -> list[str]:
    user = require_config(config, "user")
    host = str(config.get("host", "127.0.0.1")).strip() or "127.0.0.1"
    port = int(config.get("port", 3306))

    return [
        f"--host={host}",
        f"--port={port}",
        f"--user={user}",
    ]


def run_mysql_query(config: dict, sql: str) -> str:
    command = [
        resolve_tool(config, "mysql_path", "mysql.exe"),
        *connection_args(config),
        "--batch",
        "--raw",
        "--skip-column-names",
        f"--execute={sql}",
    ]

    result = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=mysql_env(config),
        check=False,
    )

    if result.returncode != 0:
        error_text = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"MySQL sorgusu basarisiz oldu:\n{error_text}")

    return result.stdout.decode("utf-8", errors="replace")


def list_non_system_databases(config: dict) -> list[str]:
    excluded_databases = {
        str(database).strip()
        for database in config.get("excluded_databases", sorted(SYSTEM_DATABASES))
        if str(database).strip()
    }
    command = [
        resolve_tool(config, "mysql_path", "mysql.exe"),
        *connection_args(config),
        "--batch",
        "--skip-column-names",
        "--execute=SHOW DATABASES",
    ]

    result = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=mysql_env(config),
        check=False,
    )

    if result.returncode != 0:
        error_text = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Veritabani listesi alinamadi:\n{error_text}")

    databases = [
        line.strip()
        for line in result.stdout.decode("utf-8", errors="replace").splitlines()
        if line.strip() and line.strip() not in excluded_databases
    ]

    return sorted(databases)


def list_database_objects(config: dict, database: str) -> list[dict[str, str]]:
    output = run_mysql_query(config, f"SHOW FULL TABLES FROM {quote_identifier(database)}")
    objects: list[dict[str, str]] = []
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        objects.append({"name": parts[0], "type": parts[1]})
    return sorted(objects, key=lambda item: (item["type"], item["name"]))


def show_create_database(config: dict, database: str) -> str:
    output = run_mysql_query(config, f"SHOW CREATE DATABASE {quote_identifier(database)}")
    first_line = output.splitlines()[0] if output.splitlines() else ""
    parts = first_line.split("\t", 1)
    create_sql = parts[1] if len(parts) == 2 else f"CREATE DATABASE IF NOT EXISTS {quote_identifier(database)}"
    create_sql = create_sql.replace("CREATE DATABASE", "CREATE DATABASE IF NOT EXISTS", 1)
    return f"{create_sql};\nUSE {quote_identifier(database)};\n"


def selected_databases(config: dict) -> list[str]:
    backup_scope = str(config.get("backup_scope", "single_database")).strip().lower()
    if backup_scope == "all_non_system":
        databases = list_non_system_databases(config)
        if not databases:
            raise RuntimeError("Yedeklenecek kullanici veritabani bulunamadi.")
        return databases

    if "databases" in config:
        databases = [str(database).strip() for database in config["databases"] if str(database).strip()]
        if databases:
            return databases

    return [require_config(config, "database")]


def build_dump_command(config: dict, databases: list[str]) -> tuple[list[str], dict[str, str]]:
    if not databases:
        raise ValueError("Yedeklenecek veritabani listesi bos.")

    command = [
        resolve_tool(config, "mysqldump_path", "mysqldump.exe"),
        *connection_args(config),
        "--single-transaction",
        "--quick",
        "--routines",
        "--triggers",
        "--events",
        "--default-character-set=utf8mb4",
        "--skip-comments",
    ]

    if bool(config.get("order_by_primary", True)):
        command.append("--order-by-primary")

    for extra_arg in config.get("extra_mysqldump_args", []):
        command.append(str(extra_arg))

    use_databases_option = bool(config.get("use_databases_option", True))
    if use_databases_option or len(databases) > 1:
        command.extend(["--databases", *databases])
    else:
        command.append(databases[0])

    return command, mysql_env(config)


def build_table_dump_command(config: dict, database: str, table: str) -> tuple[list[str], dict[str, str]]:
    command = [
        resolve_tool(config, "mysqldump_path", "mysqldump.exe"),
        *connection_args(config),
        "--single-transaction",
        "--quick",
        "--triggers",
        "--default-character-set=utf8mb4",
        "--skip-comments",
    ]

    if bool(config.get("order_by_primary", True)):
        command.append("--order-by-primary")

    for extra_arg in config.get("extra_mysqldump_args", []):
        command.append(str(extra_arg))

    command.extend([database, table])
    return command, mysql_env(config)


def run_dump(config: dict, target_path: Path, databases: list[str]) -> None:
    command, env = build_dump_command(config, databases)

    with target_path.open("wb") as dump_file:
        result = subprocess.run(
            command,
            stdout=dump_file,
            stderr=subprocess.PIPE,
            env=env,
            check=False,
        )

    if result.returncode != 0:
        target_path.unlink(missing_ok=True)
        error_text = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"mysqldump basarisiz oldu:\n{error_text}")


def run_table_dump(config: dict, target_path: Path, database: str, table: str) -> None:
    command, env = build_table_dump_command(config, database, table)

    with target_path.open("wb") as dump_file:
        result = subprocess.run(
            command,
            stdout=dump_file,
            stderr=subprocess.PIPE,
            env=env,
            check=False,
        )

    if result.returncode != 0:
        target_path.unlink(missing_ok=True)
        error_text = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"{database}.{table} dump basarisiz oldu:\n{error_text}")


def build_backup_tree(root: Path, display_name: str | None = None) -> str:
    def render_dir(path: Path, prefix: str = "") -> list[str]:
        entries = sorted(path.iterdir(), key=lambda item: (item.is_file(), item.name.lower()))
        lines: list[str] = []
        for index, entry in enumerate(entries):
            connector = "`-- " if index == len(entries) - 1 else "|-- "
            lines.append(f"{prefix}{connector}{entry.name}")
            if entry.is_dir():
                extension = "    " if index == len(entries) - 1 else "|   "
                lines.extend(render_dir(entry, prefix + extension))
        return lines

    return "\n".join([display_name or root.name, *render_dir(root)]) + "\n"


def emit_progress(progress_callback, completed: int, total: int, message: str) -> None:
    if progress_callback:
        progress_callback(completed, total, message)


def emit_result(result_callback, status: str, message: str, backup_path: str | None = None) -> None:
    if result_callback:
        result_callback(status, message, backup_path)


def console_progress(completed: int, total: int, message: str) -> None:
    total = max(total, 1)
    completed = max(0, min(completed, total))
    percent = int((completed / total) * 100)
    bar_width = 30
    filled = int((percent / 100) * bar_width)
    bar = "#" * filled + "-" * (bar_width - filled)
    print(f"[{bar}] %{percent:3d} ({completed}/{total}) {message}", flush=True)


def backup_split_by_table(config_path: Path, config: dict, databases: list[str], progress_callback=None, result_callback=None) -> int:
    output_dir = Path(config.get("output_dir", "backups")).expanduser()
    if not output_dir.is_absolute():
        output_dir = config_path.parent / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    state_path = output_dir / STATE_FILE_NAME
    state = load_json(state_path)
    previous_hashes = state.get("table_hashes", {})

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    prefix = str(config.get("file_prefix", "mysql_user_databases")).strip() or "mysql_user_databases"
    final_dir = output_dir / f"{prefix}_{timestamp}"
    work_dir = output_dir / f".{prefix}_{timestamp}.partial"
    if work_dir.exists():
        shutil.rmtree(work_dir)

    emit_progress(progress_callback, 0, 1, "Veritabani ve tablo listesi aliniyor...")
    database_objects = {database: list_database_objects(config, database) for database in databases}
    total_items = sum(len(objects) + 1 for objects in database_objects.values())
    completed = 0
    changed = False
    table_hashes: dict[str, str] = {}
    manifest = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "format": "split_by_table",
        "databases": [],
        "errors": [],
    }

    try:
        for database, objects in database_objects.items():
            database_dir = work_dir / "databases" / safe_filename(database)
            tables_dir = database_dir / "tables"
            views_dir = database_dir / "views"
            tables_dir.mkdir(parents=True, exist_ok=True)
            views_dir.mkdir(parents=True, exist_ok=True)

            create_database_path = database_dir / "_create_database.sql"
            create_database_path.write_text(show_create_database(config, database), encoding="utf-8")
            completed += 1
            emit_progress(progress_callback, completed, total_items, f"{database} semasi yazildi.")

            db_manifest = {"name": database, "tables": [], "views": []}
            for db_object in objects:
                name = db_object["name"]
                object_type = db_object["type"].upper()
                folder = views_dir if object_type == "VIEW" else tables_dir
                object_path = folder / f"{safe_filename(name)}.sql"
                hash_key = f"{database}.{name}"

                try:
                    run_table_dump(config, object_path, database, name)
                    current_hash = sha256_file(object_path)
                    table_hashes[hash_key] = current_hash
                    if previous_hashes.get(hash_key) != current_hash:
                        changed = True

                    entry = {
                        "name": name,
                        "type": object_type,
                        "path": str(object_path.relative_to(work_dir)),
                        "sha256": current_hash,
                        "size_bytes": object_path.stat().st_size,
                    }
                    if object_type == "VIEW":
                        db_manifest["views"].append(entry)
                    else:
                        db_manifest["tables"].append(entry)
                except Exception as exc:
                    changed = True
                    manifest["errors"].append({"database": database, "object": name, "error": str(exc)})

                completed += 1
                emit_progress(progress_callback, completed, total_items, f"{database}.{name} yedeklendi.")

            manifest["databases"].append(db_manifest)

        if not changed and not manifest["errors"]:
            shutil.rmtree(work_dir, ignore_errors=True)
            message = "Degisiklik yok. Yeni yedek klasoru olusturulmadi."
            print(message)
            emit_progress(progress_callback, total_items, total_items, "Degisiklik yok.")
            emit_result(result_callback, "unchanged", message)
            return 0

        manifest["completed_at"] = datetime.now().isoformat(timespec="seconds")
        manifest["has_errors"] = bool(manifest["errors"])
        write_json(work_dir / "backup_manifest.json", manifest)
        (work_dir / "BACKUP_TREE.txt").write_text(build_backup_tree(work_dir, final_dir.name), encoding="utf-8")

        if final_dir.exists():
            shutil.rmtree(final_dir)
        work_dir.replace(final_dir)

        new_state = {
            "format": "split_by_table",
            "databases": databases,
            "table_hashes": table_hashes,
            "last_backup": str(final_dir),
            "last_checked_at": datetime.now().isoformat(timespec="seconds"),
        }
        write_json(state_path, new_state)

        message = f"Tablo bazli yedek olusturuldu: {final_dir}"
        print(message)
        if manifest["errors"]:
            error_message = "Bazi tablolar yedeklenemedi. Detay: backup_manifest.json"
            print(error_message)
            emit_result(result_callback, "partial", error_message, str(final_dir))
            return 1
        emit_result(result_callback, "created", message, str(final_dir))
        return 0
    except Exception:
        if work_dir.exists():
            print(f"Yedekleme yarida kaldi. Kismen olusan dosyalar burada: {work_dir}")
        raise


def backup_if_changed(config_path: Path, progress_callback=None, result_callback=None) -> int:
    config = load_json(config_path)
    if not config:
        raise FileNotFoundError(
            f"{config_path} bulunamadi veya bos. Once config.example.json dosyasini "
            "config.json olarak kopyalayip ayarlari doldurun."
        )

    databases = selected_databases(config)
    if str(config.get("backup_format", "split_by_table")).strip().lower() == "split_by_table":
        return backup_split_by_table(config_path, config, databases, progress_callback, result_callback)

    output_dir = Path(config.get("output_dir", "backups")).expanduser()
    if not output_dir.is_absolute():
        output_dir = config_path.parent / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    state_path = output_dir / STATE_FILE_NAME
    state = load_json(state_path)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    default_prefix = "mysql_user_databases" if len(databases) > 1 else databases[0]
    prefix = str(config.get("file_prefix", default_prefix)).strip() or default_prefix

    with tempfile.NamedTemporaryFile(
        prefix=f".{prefix}_",
        suffix=".sql.tmp",
        dir=output_dir,
        delete=False,
    ) as temp_file:
        temp_path = Path(temp_file.name)

    try:
        print(f"Yedeklenecek veritabanlari: {', '.join(databases)}")
        run_dump(config, temp_path, databases)
        current_hash = sha256_file(temp_path)
        previous_hash = state.get("last_hash")

        if previous_hash == current_hash:
            temp_path.unlink(missing_ok=True)
            message = "Degisiklik yok. Yeni yedek olusturulmadi."
            print(message)
            emit_result(result_callback, "unchanged", message)
            return 0

        backup_path = output_dir / f"{prefix}_{timestamp}.sql"
        temp_path.replace(backup_path)

        new_state = {
            "databases": databases,
            "last_hash": current_hash,
            "last_backup": str(backup_path),
            "last_checked_at": datetime.now().isoformat(timespec="seconds"),
            "size_bytes": backup_path.stat().st_size,
        }
        write_json(state_path, new_state)

        if previous_hash:
            message = f"Degisiklik bulundu. Yeni yedek: {backup_path}"
        else:
            message = f"Ilk yedek olusturuldu: {backup_path}"
        print(message)
        emit_result(result_callback, "created", message, str(backup_path))
        return 0
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="MySQL veritabanini onceki yedekle karsilastirip gerekirse SQL yedegi alir."
    )
    parser.add_argument(
        "--config",
        default=DEFAULT_CONFIG_PATH,
        help="Config dosyasi yolu. Varsayilan: config.json",
    )
    parser.add_argument(
        "--console-progress",
        action="store_true",
        help="Terminalde yedekleme ilerlemesini progress bar olarak gosterir.",
    )
    parser.add_argument(
        "--result-file",
        default="",
        help="Calisma sonucunu JSON olarak yazacagi dosya yolu.",
    )
    return parser.parse_args()


def write_run_result(path: str, result: dict) -> None:
    if not path:
        return

    result_path = Path(path).expanduser().resolve()
    result_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(result_path, result)


def main() -> int:
    args = parse_args()
    config_path = Path(args.config).expanduser().resolve()
    run_result = {
        "status": "unknown",
        "message": "Yedekleme sonucu bilinmiyor.",
        "backup_path": "",
        "finished_at": datetime.now().isoformat(timespec="seconds"),
    }

    def result_callback(status: str, message: str, backup_path: str | None = None) -> None:
        run_result.update(
            {
                "status": status,
                "message": message,
                "backup_path": backup_path or "",
                "finished_at": datetime.now().isoformat(timespec="seconds"),
            }
        )

    try:
        progress_callback = console_progress if args.console_progress else None
        exit_code = backup_if_changed(config_path, progress_callback, result_callback)
        if run_result["status"] == "unknown":
            run_result.update(
                {
                    "status": "completed",
                    "message": "Yedekleme analizi tamamlandi.",
                    "finished_at": datetime.now().isoformat(timespec="seconds"),
                }
            )
        write_run_result(args.result_file, run_result)
        return exit_code
    except Exception as exc:
        message = f"Hata: {exc}"
        print(message, file=sys.stderr)
        run_result.update(
            {
                "status": "error",
                "message": message,
                "finished_at": datetime.now().isoformat(timespec="seconds"),
            }
        )
        write_run_result(args.result_file, run_result)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
