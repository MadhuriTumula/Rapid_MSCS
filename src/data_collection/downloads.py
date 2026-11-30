"""Download a public file once and reuse the local copy."""

from pathlib import Path
from urllib.request import Request, urlopen

from utils.exceptions import ProjectError


def download_file(url: str, destination: Path, user_agent: str, *, refresh: bool) -> Path:
    """Save ``url`` to ``destination`` unless a cached file is already present."""
    if destination.is_file() and destination.stat().st_size > 0 and not refresh:
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".partial")
    request = Request(url, headers={"User-Agent": user_agent})
    try:
        with urlopen(request, timeout=180) as response, temporary.open("wb") as handle:
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                handle.write(chunk)
    except OSError as exc:
        if temporary.exists():
            temporary.unlink()
        raise ProjectError(f"Download failed for {url}: {exc}") from exc
    temporary.replace(destination)
    return destination


def filter_delimited_download(
    url: str,
    destination: Path,
    user_agent: str,
    *,
    refresh: bool,
    prefix: str,
    delimiter: str = "|",
) -> tuple[Path, int]:
    """Keep the header and rows whose first field starts with ``prefix``."""
    if destination.is_file() and destination.stat().st_size > 0 and not refresh:
        with destination.open("r", encoding="utf-8") as handle:
            kept = max(sum(1 for _line in handle) - 1, 0)
        return destination, kept
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".partial")
    request = Request(url, headers={"User-Agent": user_agent})
    kept = 0
    try:
        with urlopen(request, timeout=180) as response, temporary.open("w", encoding="utf-8") as handle:
            header = response.readline().decode("utf-8")
            if delimiter not in header:
                raise ProjectError(f"ACS file from {url} does not use the expected delimiter")
            handle.write(header)
            for raw_line in response:
                line = raw_line.decode("utf-8")
                field = line.split(delimiter, 1)[0]
                if field.startswith(prefix):
                    handle.write(line)
                    kept += 1
    except OSError as exc:
        if temporary.exists():
            temporary.unlink()
        raise ProjectError(f"ACS download failed for {url}: {exc}") from exc
    temporary.replace(destination)
    return destination, kept
