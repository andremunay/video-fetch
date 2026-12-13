"""Test helpers for what a run leaves in Downloads/Video Fetch."""

from pathlib import Path


def fake_download(formats="test", title="", data=b"video"):
    """Stand in for download_video.download: write video.mp4 into the run's work folder."""
    def download(candidate, folder):
        video = Path(folder) / "video.mp4"
        video.write_bytes(data)
        return formats, video, title
    return download


def saved_files(downloads):
    """Return the names of everything in downloads/Video Fetch, hidden work folders included."""
    output = Path(downloads) / "Video Fetch"
    if not output.is_dir():
        return []
    return sorted(path.name for path in output.iterdir())


def saved_path(output):
    """Return the saved video path from a run's command-line output."""
    line = next(line for line in output.splitlines() if line.startswith("Saved video: "))
    return Path(line.removeprefix("Saved video: "))
