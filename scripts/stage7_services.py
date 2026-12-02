"""Owned local S7 integration services; generated credentials stay in .cache.

Model settings are read by code only and passed directly to the Runtime child
environment. No model key, raw container environment, or environment-bearing
command is written to this module's evidence or returned configuration.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time
import urllib.parse
import urllib.request

try:
    from . import model_settings
except ImportError:
    import model_settings

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache/s7-validation.json"
PG_IMAGE = "sha256:57c72fd2a128e416c7fcc499958864df5301e940bca0a56f58fddf30ffc07777"
DOCKER = ["docker", "--host", "npipe:////./pipe/dockerDesktopLinuxEngine"] if os.name == "nt" else ["docker"]
INSPECT = '{"id":{{json .Id}},"state":{{json .State}},"labels":{{json .Config.Labels}},"image":{{json .Image}},"ports":{{json .NetworkSettings.Ports}}}'


class ServiceError(RuntimeError):
    """A fixed diagnostic code, never an external command or secret value."""


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _child_env(extra: dict | None = None) -> dict:
    env = {key: value for key, value in os.environ.items() if not key.startswith("DEEPSEEK_") and key not in {"FINRUN_CHECKPOINT_DSN", "FINRUN_MODEL_PROXY"}}
    if extra:
        env.update(extra)
    return env


def _docker(*args: str, data: bytes | None = None, env: dict | None = None, timeout: int = 45, check: bool = True) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run([*DOCKER, *args], input=data, capture_output=True, timeout=timeout, cwd=ROOT, env=_child_env(env))
    except (OSError, subprocess.SubprocessError):
        raise ServiceError("DOCKER_TRANSPORT_FAILED") from None
    if check and result.returncode:
        raise ServiceError("DOCKER_OPERATION_FAILED")
    return result


def _text(*args: str, **kwargs) -> str:
    return _docker(*args, **kwargs).stdout.decode("utf8").strip()


def _inspect(container: str) -> dict:
    return json.loads(_text("inspect", "--format", INSPECT, container))


def _owned(container: str, cfg: dict) -> dict:
    info = _inspect(container)
    labels = info.get("labels") or {}
    if labels.get("io.finrun.project") != "finrun" or labels.get("io.finrun.validation") != cfg["validation_id"]:
        raise ServiceError("RESOURCE_OWNERSHIP_MISMATCH")
    return info


def load_config() -> dict:
    if CACHE.is_symlink() or not CACHE.is_file() or CACHE.stat().st_size > 65536:
        raise ServiceError("SERVICE_CONFIG_MISSING")
    cfg = json.loads(CACHE.read_text("utf8"))
    if not re.fullmatch(r"[0-9a-f]{12}", cfg.get("validation_id", "")) or cfg.get("deployment") != "s7-" + cfg["validation_id"]:
        raise ServiceError("SERVICE_CONFIG_INVALID")
    return cfg


def _save(cfg: dict) -> None:
    if any(key.startswith("DEEPSEEK_") or key in {"model_key", "api_key"} for key in cfg):
        raise ServiceError("SECRET_CONFIG_FIELD_REJECTED")
    CACHE.parent.mkdir(exist_ok=True)
    pending = CACHE.with_suffix(".json.tmp")
    pending.write_text(json.dumps(cfg, indent=2) + "\n", "utf8")
    pending.replace(CACHE)


def _record(name: str, value: dict) -> Path:
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = ROOT / "artifacts/validation" / f"s7-{name}-{stamp}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(value, indent=2) + "\n", "utf8")
    return target


def _image(reference: str) -> str:
    value = _text("image", "inspect", reference, "--format", "{{.Id}}|{{.Os}}|{{.Architecture}}")
    pieces = value.split("|")
    if len(pieces) != 3 or pieces[1:] != ["linux", "amd64"] or not re.fullmatch(r"sha256:[0-9a-f]{64}", pieces[0]):
        raise ServiceError("IMAGE_CONTENT_OR_PLATFORM_INVALID")
    return pieces[0]


def _labels(cfg: dict, role: str) -> list[str]:
    return ["--label", "io.finrun.project=finrun", "--label", "io.finrun.validation=" + cfg["validation_id"], "--label", "io.finrun.service=" + role]


def _proxy() -> dict:
    result = {}
    for kind, proxy in urllib.request.getproxies().items():
        if kind not in ("http", "https") or not proxy:
            continue
        parsed = urllib.parse.urlsplit(proxy if "://" in proxy else "http://" + proxy)
        if parsed.hostname in ("localhost", "127.0.0.1"):
            proxy = urllib.parse.urlunsplit(parsed._replace(netloc=parsed.netloc.replace(parsed.hostname, "host.docker.internal")))
        result[kind.upper() + "_PROXY"] = proxy
    result["NO_PROXY"] = "127.0.0.1,localhost,postgres,finance-data,runtime"
    return result


def _dsn(user: str, password: str, host: str, port: int | str = 5432, checkpoint: bool = False) -> str:
    query = {"sslmode": "disable"}
    if checkpoint:
        query["options"] = "-csearch_path=langgraph"
    return f"postgresql://{user}:{urllib.parse.quote(password, safe='')}@{host}:{port}/finrun?{urllib.parse.urlencode(query)}"


def psql(sql: str, *, role: str = "finrun", cfg: dict | None = None, check: bool = True) -> subprocess.CompletedProcess:
    """Execute fixed validation SQL in the owned DB; callers must not log DSNs."""
    cfg = cfg or load_config()
    if role not in {"finrun", "cp_owner", "cp_worker"}:
        raise ServiceError("DATABASE_ROLE_INVALID")
    _owned(cfg["postgres_container_id"], cfg)
    return _docker("exec", "-i", cfg["postgres_container_id"], "psql", "-U", role, "-d", "finrun", "-v", "ON_ERROR_STOP=1", "-At", data=sql.encode("utf8"), check=check)


def _stop_remove(container: str, cfg: dict) -> dict:
    info = _owned(container, cfg)
    if info["state"]["Running"]:
        _docker("stop", "--time", "40", container, timeout=55)
    after = _owned(container, cfg)
    if after["state"]["Running"]:
        raise ServiceError("SERVICE_EXIT_UNCONFIRMED")
    _docker("rm", container)
    return {"id": info["id"], "exit_confirmed": True, "removed": True}


def _checkpoint(command: str, payload: dict, cfg: dict) -> dict:
    if command not in {"checkpoint.setup", "checkpoint.inspect"}:
        raise ServiceError("CHECKPOINT_COMMAND_INVALID")
    name = "finrun-s7-checkpoint-" + secrets.token_hex(6)
    ident = _text("create", "-i", "--pull=never", "--name", name, *_labels(cfg, "checkpoint-helper"), "--network", cfg["network"], "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges=true", "--memory=512m", "--pids-limit=64", "--cpus=1", "--tmpfs", "/tmp:rw,size=32m,mode=1777", cfg["agent_image_id"], command)
    cfg["containers"].append(ident)
    _save(cfg)
    try:
        result = _docker("start", "-ai", ident, data=(json.dumps(payload) + "\n").encode("utf8"), timeout=90, check=False)
        info = _owned(ident, cfg)
        if result.returncode or info["state"]["Running"] or info["state"]["ExitCode"] != 0:
            raise ServiceError("CHECKPOINT_COMMAND_FAILED")
        output = json.loads(result.stdout.decode("utf8"))
        if not isinstance(output, dict):
            raise ServiceError("CHECKPOINT_REPLY_INVALID")
        return output
    finally:
        _stop_remove(ident, cfg)


def checkpoint_inspect(run_id: str, cfg: dict | None = None) -> dict:
    cfg = cfg or load_config()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", run_id):
        raise ServiceError("RUN_ID_INVALID")
    # Resolve the current final code image for this helper without changing a
    # running Worker or re-running setup migrations.
    cfg["agent_image_id"] = _image(cfg.get("agent_image_ref", "finrun-agent:s6"))
    return _checkpoint("checkpoint.inspect", {"checkpoint_dsn": cfg["checkpoint_dsn"], "run_id": run_id}, cfg)


def _setup_roles(cfg: dict) -> dict:
    admin_password = secrets.token_urlsafe(36)
    worker_password = secrets.token_urlsafe(36)
    cfg["checkpoint_admin_dsn"] = _dsn("cp_owner", admin_password, "postgres", checkpoint=True)
    cfg["checkpoint_dsn"] = _dsn("cp_worker", worker_password, "postgres", checkpoint=True)
    _save(cfg)
    sql = f"""REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON DATABASE finrun FROM PUBLIC;
CREATE ROLE cp_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{admin_password}';
CREATE ROLE cp_worker LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{worker_password}';
GRANT CONNECT ON DATABASE finrun TO cp_owner,cp_worker;
CREATE SCHEMA langgraph AUTHORIZATION cp_owner;
CREATE SCHEMA IF NOT EXISTS app AUTHORIZATION finrun;
REVOKE ALL ON SCHEMA app FROM PUBLIC,cp_owner,cp_worker;
ALTER ROLE cp_owner IN DATABASE finrun SET search_path=langgraph;
ALTER ROLE cp_worker IN DATABASE finrun SET search_path=langgraph;
GRANT USAGE ON SCHEMA langgraph TO cp_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE cp_owner IN SCHEMA langgraph GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO cp_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE cp_owner IN SCHEMA langgraph GRANT USAGE,SELECT,UPDATE ON SEQUENCES TO cp_worker;
CREATE TABLE app.s7_access_probe(id integer PRIMARY KEY);
"""
    psql(sql, cfg=cfg)
    setup = _checkpoint("checkpoint.setup", {"checkpoint_dsn": cfg["checkpoint_admin_dsn"]}, cfg)
    if setup != {"setup": True}:
        raise ServiceError("CHECKPOINT_SETUP_NOT_CONFIRMED")
    psql("CREATE TABLE langgraph.s7_role_probe(id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,payload text);", role="cp_owner", cfg=cfg)
    checks = {}
    checks["worker_checkpoint_select"] = psql("SELECT count(*) FROM langgraph.checkpoints;", role="cp_worker", cfg=cfg, check=False).returncode == 0
    checks["worker_checkpoint_dml_and_sequence"] = psql("BEGIN; INSERT INTO langgraph.s7_role_probe(payload) VALUES('probe') RETURNING id; UPDATE langgraph.s7_role_probe SET payload='changed'; SELECT count(*) FROM langgraph.s7_role_probe; DELETE FROM langgraph.s7_role_probe; ROLLBACK;", role="cp_worker", cfg=cfg, check=False).returncode == 0
    for label, statement in {
        "worker_app_select_denied": "SELECT * FROM app.s7_access_probe;",
        "worker_app_insert_denied": "INSERT INTO app.s7_access_probe VALUES(1);",
        "worker_langgraph_create_denied": "CREATE TABLE langgraph.s7_forbidden(id integer);",
        "worker_public_create_denied": "CREATE TABLE public.s7_forbidden(id integer);",
        "worker_database_create_denied": "CREATE SCHEMA s7_forbidden;",
    }.items():
        checks[label] = psql(statement, role="cp_worker", cfg=cfg, check=False).returncode != 0
    owned = psql("SELECT count(*) FROM pg_tables WHERE schemaname='langgraph' AND tableowner='cp_owner' AND tablename IN ('checkpoints','checkpoint_blobs','checkpoint_writes','checkpoint_migrations');", cfg=cfg).stdout.decode("utf8").strip()
    checks["saver_tables_owned_by_migration_role"] = owned == "4"
    psql("DROP TABLE langgraph.s7_role_probe;", role="cp_owner", cfg=cfg)
    psql("DROP TABLE app.s7_access_probe;", cfg=cfg)
    if not all(checks.values()):
        raise ServiceError("CHECKPOINT_DATABASE_ROLE_ISOLATION_FAILED")
    cfg["checkpoint_setup_complete"] = True
    _save(cfg)
    return checks


def _no_child_resources(cfg: dict) -> None:
    ids = _text("ps", "-aq", "--filter", "label=io.finrun.deployment=" + cfg["deployment"]).split()
    if ids:
        raise ServiceError("WORKER_OR_TOOL_RESOURCES_REMAIN")


def _idle(cfg: dict) -> None:
    _no_child_resources(cfg)
    exists = psql("SELECT to_regclass('app.runtime_meta') IS NOT NULL;", cfg=cfg).stdout.decode("utf8").strip()
    if exists == "t":
        sql = f"SELECT count(*) FROM app.runtime_meta WHERE deployment='{cfg['deployment']}' AND active_attempt_id IS NOT NULL; SELECT count(*) FROM app.runs WHERE deployment='{cfg['deployment']}' AND status='queued'; SELECT count(*) FROM app.monitor_checks c JOIN app.monitors m ON m.id=c.monitor_id WHERE m.deployment='{cfg['deployment']}' AND c.finished_at IS NULL;"
        if psql(sql, cfg=cfg).stdout.decode("utf8").strip().splitlines() != ["0", "0", "0"]:
            raise ServiceError("RUNTIME_NOT_IDLE")


def _runtime(cfg: dict, variant: str, invalid_key: bool) -> None:
    if variant not in {"cashflow", "debt"}:
        raise ServiceError("SAMPLE_VARIANT_INVALID")
    settings = model_settings.load()
    cfg["runtime_image_id"] = _image("finrun-runtime:s7")
    cfg["agent_image_id"] = _image(cfg.get("agent_image_ref", "finrun-agent:s6"))
    cfg["tool_image_id"] = _image(cfg.get("tool_image_ref", "finrun-tools:s6"))
    cfg["worker_image_id"] = cfg["agent_image_id"]
    cfg["model_name"] = settings.model
    cfg["sample_variant"] = variant
    cfg["invalid_key_validation"] = bool(invalid_key)
    proxy = _proxy()
    env = {
        "FINRUN_DATABASE_URL": cfg["internal_dsn"], "FINRUN_DEPLOYMENT": cfg["deployment"],
        "FINRUN_BIND": "0.0.0.0:8080", "FINRUN_ORIGIN": "http://127.0.0.1:8080",
        "FINRUN_DOCKER_HOST": "unix:///var/run/docker.sock", "FINRUN_ARTIFACTS": "/var/lib/finrun/artifacts",
        "FINRUN_SAMPLE_FILE": "/opt/finrun/contracts/fixtures/tool_metrics_sample.json",
        "FINRUN_TOOL_IMAGE": cfg["tool_image_id"], "FINRUN_WORKER_IMAGE": cfg["agent_image_id"],
        "FINRUN_WORKER_NETWORK": cfg["network"], "FINRUN_WORKER_URL": "http://runtime:8080",
        "FINRUN_DATA_URL": "http://finance-data:8090", "FINRUN_DATA_TOKEN": cfg["data_token"],
        "FINRUN_AGENT_ENABLED": "1", "FINRUN_MODEL_MODE": cfg.get("model_mode", "live"), "FINRUN_CHECKPOINT_DSN": cfg["checkpoint_dsn"],
        "FINRUN_MONITOR_ENABLED": "1", "FINRUN_MONITOR_SAMPLE_FILE": "/opt/finrun/contracts/fixtures/monitor_sample_versions.json", "FINRUN_MONITOR_SAMPLE_CASE_FILE": "/var/lib/finrun/artifacts/monitor-sample-case.json", "FINRUN_SAMPLE_VARIANT": variant, "DEEPSEEK_MODEL": settings.model,
        "DEEPSEEK_API_KEY": "sk-controlled-s7-no-external-request" if cfg.get("model_mode")=="mock" else ("sk-invalid-s7-" + secrets.token_hex(16) if invalid_key else settings.key),
        "FINRUN_MODEL_PROXY": proxy.get("HTTPS_PROXY", proxy.get("HTTP_PROXY", "")),
    }
    args = ["run", "-d", "--pull=never", "--name", "finrun-s7-runtime-" + cfg["validation_id"] + "-" + secrets.token_hex(3), *_labels(cfg, "runtime"), "--network", cfg["network"], "--network-alias", "runtime", "--publish", "127.0.0.1:8080:8080", "--mount", "type=bind,source=/var/run/docker.sock,target=/var/run/docker.sock", "--mount", "type=volume,source=" + cfg["artifacts_volume"] + ",target=/var/lib/finrun/artifacts", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges=true", "--memory=512m", "--pids-limit=128", "--cpus=1", "--tmpfs", "/tmp:rw,size=32m,mode=1777"]
    for name in env:
        args += ["--env", name]
    ident = _text(*args, cfg["runtime_image_id"], env=env)
    cfg["containers"].append(ident)
    cfg["runtime_container_id"] = ident
    cfg["runtime_url"] = "http://127.0.0.1:8080"
    cfg["runtime_generation"] = cfg.get("runtime_generation", 0) + 1
    _save(cfg)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if not _owned(ident, cfg)["state"]["Running"]:
            raise ServiceError("RUNTIME_EXITED_BEFORE_READY")
        try:
            with opener.open(cfg["runtime_url"] + "/healthz", timeout=1) as response:
                if response.status == 200 and json.load(response).get("ready") is True:
                    return
        except (OSError, ValueError):
            pass
        time.sleep(0.2)
    raise ServiceError("RUNTIME_READINESS_TIMEOUT")


def start(variant: str = "cashflow", invalid_key: bool = False) -> dict:
    if CACHE.exists() and not load_config().get("cleaned", False):
        raise ServiceError("PREVIOUS_VALIDATION_REQUIRES_CLEANUP")
    if variant not in {"cashflow", "debt"}:
        raise ServiceError("SAMPLE_VARIANT_INVALID")
    # Validate authorization/configuration before creating local resources.
    settings = model_settings.load()
    uid = secrets.token_hex(6)
    cfg = {"validation_id": uid, "deployment": "s7-" + uid, "network": "finrun_s7_" + uid, "volume": "finrun-s7-pgdata-" + uid, "artifacts_volume": "finrun-s7-artifacts-" + uid, "containers": [], "created_at": _now(), "cleaned": False, "model_name": settings.model}
    for key, ref in {"postgres_image_id": PG_IMAGE, "data_image_id": "finrun-data:s6", "tool_image_id": "finrun-tools:s6", "agent_image_id": "finrun-agent:s6", "runtime_image_id": "finrun-runtime:s7"}.items():
        cfg[key] = _image(ref)
    record = {"validation_id": "V-S7-SERVICES", "checked_at": _now(), "result": "fail", "uid": uid, "images": {key: value for key, value in cfg.items() if key.endswith("_image_id")}, "resources": [], "model": settings.model}
    _save(cfg)
    try:
        _text("network", "create", "--label", "io.finrun.project=finrun", "--label", "io.finrun.validation=" + uid, cfg["network"])
        for volume in (cfg["volume"], cfg["artifacts_volume"]):
            _text("volume", "create", "--label", "io.finrun.project=finrun", "--label", "io.finrun.validation=" + uid, volume)
        password = secrets.token_urlsafe(36)
        pg_env = {"POSTGRES_USER": "finrun", "POSTGRES_DB": "finrun", "POSTGRES_PASSWORD": password}
        pgid = _text("run", "-d", "--pull=never", "--name", "finrun-s7-postgres-" + uid, *_labels(cfg, "postgres"), "--network", cfg["network"], "--network-alias", "postgres", "--env", "POSTGRES_USER", "--env", "POSTGRES_DB", "--env", "POSTGRES_PASSWORD", "--publish", "127.0.0.1::5432", "--mount", "type=volume,source=" + cfg["volume"] + ",target=/var/lib/postgresql/data", "--memory=512m", "--pids-limit=128", cfg["postgres_image_id"], env=pg_env)
        cfg["containers"].append(pgid)
        cfg["postgres_container_id"] = pgid
        port = _owned(pgid, cfg)["ports"]["5432/tcp"][0]["HostPort"]
        cfg["postgres_port"] = int(port)
        cfg["dsn"] = _dsn("finrun", password, "127.0.0.1", port)
        cfg["internal_dsn"] = _dsn("finrun", password, "postgres")
        cfg["data_token"] = secrets.token_urlsafe(36)
        _save(cfg)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            ready = psql("SELECT version();", cfg=cfg, check=False)
            if ready.returncode == 0:
                record["postgres_version"] = ready.stdout.decode("utf8").strip()
                break
            time.sleep(0.2)
        else:
            raise ServiceError("POSTGRES_READINESS_TIMEOUT")
        record["checkpoint_role_checks"] = _setup_roles(cfg)
        proxy = _proxy()
        data_env = {**proxy, "FINRUN_DATA_TOKEN": cfg["data_token"]}
        args = ["run", "-d", "--pull=never", "--name", "finrun-s7-data-" + uid, *_labels(cfg, "finance-data"), "--network", cfg["network"], "--network-alias", "finance-data", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges=true", "--memory=512m", "--pids-limit=64", "--cpus=1", "--tmpfs", "/tmp:rw,size=32m,mode=1777"]
        for key in data_env:
            args += ["--env", key]
        dataid = _text(*args, cfg["data_image_id"], env=data_env)
        cfg["containers"].append(dataid)
        cfg["data_container_id"] = dataid
        cfg["data_url"] = "http://finance-data:8090"
        _save(cfg)
        probe = "import json,urllib.request; print(json.dumps(json.load(urllib.request.urlopen('http://127.0.0.1:8090/healthz',timeout=1))))"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            health = _docker("exec", dataid, "python", "-c", probe, check=False)
            if health.returncode == 0:
                cfg["data_instance_id"] = json.loads(health.stdout)["instance_id"]
                break
            time.sleep(0.2)
        else:
            raise ServiceError("DATA_READINESS_TIMEOUT")
        record["source_proxy_configured"] = bool(proxy.get("HTTPS_PROXY") or proxy.get("HTTP_PROXY"))
        _runtime(cfg, variant, invalid_key)
        record["resources"] = [cfg["postgres_container_id"], cfg["data_container_id"], cfg["runtime_container_id"]]
        record["result"] = "pass"
        cfg["services_ready"] = True
        return cfg
    except (OSError, ValueError, KeyError, ServiceError):
        record["error_code"] = "SERVICE_PREPARATION_FAILED"
        raise
    finally:
        _save(cfg)
        evidence = _record("services", record)
        cfg["services_evidence"] = str(evidence.relative_to(ROOT))
        _save(cfg)


def restart(variant: str = "cashflow", invalid_key: bool = False) -> dict:
    if variant not in {"cashflow", "debt"}:
        raise ServiceError("SAMPLE_VARIANT_INVALID")
    # Check local configuration and image availability before stopping a
    # working controller; no user credential is returned or persisted.
    model_settings.load()
    cfg = load_config()
    _image("finrun-runtime:s7")
    _image(cfg.get("agent_image_ref", "finrun-agent:s6"))
    if cfg.get("cleaned"):
        raise ServiceError("SERVICES_ALREADY_CLEANED")
    _idle(cfg)
    old = cfg["runtime_container_id"]
    removed = _stop_remove(old, cfg)
    _idle(cfg)
    # Refresh fixed image IDs each generation. The existing checkpoint schema
    # remains in place; runtime role has no permission to run saver migrations.
    _runtime(cfg, variant, invalid_key)
    record = {"validation_id": "V-S7-RESTART", "checked_at": _now(), "result": "pass", "uid": cfg["validation_id"], "previous_runtime": removed, "runtime_id": cfg["runtime_container_id"], "runtime_image_id": cfg["runtime_image_id"], "agent_image_id": cfg["agent_image_id"], "generation": cfg["runtime_generation"], "sample_variant": variant, "invalid_key_validation": bool(invalid_key), "same_database": True, "same_artifacts_volume": True}
    cfg["restart_evidence"] = str(_record("restart", record).relative_to(ROOT))
    _save(cfg)
    return cfg


def cleanup() -> dict:
    cfg = load_config()
    record = {"validation_id": "V-S7-CLEANUP", "checked_at": _now(), "result": "fail", "uid": cfg["validation_id"], "containers": [], "retained_volumes": [cfg["volume"], cfg["artifacts_volume"]]}
    try:
        if not cfg.get("cleaned"):
            _no_child_resources(cfg)
            ids = _text("ps", "-aq", "--filter", "label=io.finrun.validation=" + cfg["validation_id"]).split()
            # Stop admission/controller first, then confirm no dynamic children
            # appeared before stopping source/DB services.
            runtime_id = cfg.get("runtime_container_id")
            if runtime_id in ids:
                record["containers"].append(_stop_remove(runtime_id, cfg))
                ids.remove(runtime_id)
            _no_child_resources(cfg)
            if cfg.get("services_ready"):
                _idle(cfg)
            for ident in ids:
                record["containers"].append(_stop_remove(ident, cfg))
            remaining = _text("ps", "-aq", "--filter", "label=io.finrun.validation=" + cfg["validation_id"]).split()
            if remaining:
                raise ServiceError("VALIDATION_CONTAINERS_REMAIN")
            networks = _text("network", "ls", "-q", "--filter", "label=io.finrun.validation=" + cfg["validation_id"]).split()
            for ident in networks:
                network = json.loads(_text("network", "inspect", ident))[0]
                if (network.get("Labels") or {}).get("io.finrun.project") != "finrun" or network.get("Containers"):
                    raise ServiceError("NETWORK_OWNERSHIP_OR_ATTACHMENT_MISMATCH")
                _text("network", "rm", ident)
            cfg["cleaned"] = True
            cfg["services_ready"] = False
            cfg["cleaned_at"] = _now()
            _save(cfg)
        record["result"] = "pass"
        return record
    except (OSError, ValueError, KeyError, ServiceError):
        record["error_code"] = "OWNED_RESOURCE_CLEANUP_FAILED"
        raise
    finally:
        cfg["cleanup_evidence"] = str(_record("cleanup", record).relative_to(ROOT))
        _save(cfg)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("start", "restart", "cleanup"))
    parser.add_argument("--variant", choices=("cashflow", "debt"), default="cashflow")
    parser.add_argument("--invalid-key", action="store_true")
    args = parser.parse_args()
    try:
        result = cleanup() if args.action == "cleanup" else (start if args.action == "start" else restart)(variant=args.variant, invalid_key=args.invalid_key)
        print(json.dumps({"result": "pass", "action": args.action, "model": result.get("model_name"), "configuration": str(CACHE), "retained_volumes": args.action == "cleanup"}, ensure_ascii=True))
        return 0
    except (OSError, ValueError, KeyError, ServiceError, model_settings.ConfigurationError) as error:
        code = str(error) if isinstance(error, (ServiceError, model_settings.ConfigurationError)) else "SERVICE_IO_OR_CONFIGURATION_FAILED"
        print(json.dumps({"result": "fail", "action": args.action, "error_code": code}, ensure_ascii=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
