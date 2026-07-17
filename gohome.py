# gohome.py
import re
import subprocess
from dataclasses import dataclass
from time import perf_counter

import config

_FENCE_RE = re.compile(r"^```\w*\n(.*?)```$", re.DOTALL)


@dataclass
class GoHomeResult:
    output: str
    exit_code: int
    duration_ms: int


def run_gohome(
    *,
    store,
    event_id: int,
    action: str,
    prompt: str,
    source: str | None = None,
    work_dir: str | None = None,
) -> GoHomeResult:
    audit_id = store.insert_audit_entry(event_id, action, prompt, source)

    gohome_bin = config.GOHOME_BIN
    start = perf_counter()
    result = subprocess.run(
        [gohome_bin, "-yolo", "-model", "KumaNikki", "-prompt", prompt],
        capture_output=True,
        text=True,
        cwd=work_dir,
    )
    duration_ms = int((perf_counter() - start) * 1000)

    output = result.stdout.strip()
    m = _FENCE_RE.match(output)
    if m:
        output = m.group(1).strip()
    store.update_audit_entry(audit_id, output=output or result.stderr.strip(), duration_ms=duration_ms)

    return GoHomeResult(
        output=output,
        exit_code=result.returncode,
        duration_ms=duration_ms,
    )
