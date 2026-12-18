"""
Use the official Cloud Storage SDK with immutable archives and generation-fenced checkpoints.
"""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from pathlib import Path
from threading import Event

from google.api_core.exceptions import NotFound, PreconditionFailed
from google.api_core.retry import Retry
from google.cloud import storage

from outsystems import refresh
from outsystems.backups.models import Manifest, State, codec
from outsystems.exceptions import BackupError

METADATA_DISABLE_ENV = "DISABLE_GCS_PYTHON_CLIENT_OTEL_BUCKET_METADATA"


def require_bounded_metadata() -> None:
    """
    Admit SDK object operations only while background metadata fetches are disabled.

    Returns:
        None: The official SDK environment switch excludes its independent metadata worker.

    Raises:
        BackupError: The process lacks the required bounded-request configuration.
    """
    value = refresh(METADATA_DISABLE_ENV)
    if value is None or value.strip().lower() not in {"1", "true", "yes", "on"}:
        raise BackupError(f"Set {METADATA_DISABLE_ENV}=true before database archive commands")


class CheckedReader:
    """
    Bound streaming reads and honor main-thread cancellation between chunks.
    """

    def __init__(self, stream: io.BufferedReader, cancel: Event) -> None:
        """
        Retain a caller-owned source stream for tar encoding.

        Args:
            stream (io.BufferedReader): Open native backup file.
            cancel (Event): Cooperative cancellation request.

        """
        self.stream = stream
        self.cancel = cancel
        self.digest = hashlib.sha256()

    def read(self, size: int = -1) -> bytes:
        """
        Read a bounded requested block or abort the incomplete upload.

        Args:
            size (int): Number of bytes requested by tarfile.

        Returns:
            bytes: The next source block.

        Raises:
            InterruptedError: Shutdown was requested.
        """
        if self.cancel.is_set():
            raise InterruptedError("Archive transfer cancelled")
        block = self.stream.read(size)
        self.digest.update(block)
        return block


class GcsStore:
    """
    Scope all object operations to one chain prefix using ADC or GKE Workload Identity.
    """

    def __init__(self, bucket: str, prefix: str) -> None:
        """
        Create a lazy SDK client and retain the allowed object prefix.

        Creation propagates BackupError when the process permits independent metadata requests.

        Args:
            bucket (str): Configured private archive bucket.
            prefix (str): Isolated recovery-chain prefix.
        """
        require_bounded_metadata()
        self.retry = Retry(initial=1, maximum=4, deadline=30)
        self.client = storage.Client()
        self.bucket = self.client.bucket(bucket)
        self.prefix = prefix.rstrip("/") + "/"

    def blob(self, key: str) -> storage.Blob:
        """
        Reject cross-prefix references before making a storage request.

        Args:
            key (str): Complete object name within the configured chain.

        Returns:
            storage.Blob: SDK object reference.

        Raises:
            BackupError: The key escapes the selected chain or background metadata work is enabled.
        """
        # The SDK consults its process switch per operation, so refresh the admission guard too.
        require_bounded_metadata()
        if not key.startswith(self.prefix) or ".." in key.split("/"):
            raise BackupError("Archive reference escapes the selected chain")
        return self.bucket.blob(key)

    def state(self) -> tuple[State, int]:
        """
        Read the atomic publication cursor at its exact object generation.

        Returns:
            tuple[State, int]: Checked state and generation, or initial generation zero.

        Raises:
            BackupError: The stored checkpoint exceeds its budget or has an unsupported version.
        """
        blob = self.blob(self.prefix + "state.json")
        try:
            blob.reload(timeout=15, retry=self.retry)
            if blob.size is None or blob.size > 1048576:
                raise BackupError("Recovery checkpoint exceeds its metadata budget")
            generation = int(blob.generation or 0)
            data = blob.download_as_bytes(if_generation_match=generation, timeout=15, retry=self.retry)
            result = codec.structure(json.loads(data), State)
            if result.version != 1:
                raise BackupError("Unsupported recovery checkpoint version")
            return result, generation
        except NotFound:
            return State(), 0

    def checkpoint(self, state: State, generation: int) -> int:
        """
        Replace the publication cursor only while its observed generation still matches.

        Args:
            state (State): New pending or committed cursor.
            generation (int): Previously observed generation.

        Returns:
            int: Newly stored generation.
        """
        blob = self.blob(self.prefix + "state.json")
        blob.upload_from_string(
            json.dumps(codec.unstructure(state), sort_keys=True),
            content_type="application/json",
            if_generation_match=generation,
            timeout=15,
            retry=self.retry,
        )
        return int(blob.generation or 0)

    def manifest(self, key: str) -> Manifest:
        """
        Read an immutable, size-bounded archive manifest.

        Args:
            key (str): Manifest object name.

        Returns:
            Manifest: Typed manifest requiring chain validation by its consumer.

        Raises:
            BackupError: The manifest exceeds the metadata budget.
        """
        blob = self.blob(key)
        blob.reload(timeout=15, retry=self.retry)
        if blob.size is None or blob.size > 1048576:
            raise BackupError("Archive manifest exceeds its size budget")
        return codec.structure(
            json.loads(blob.download_as_bytes(if_generation_match=blob.generation, timeout=15, retry=self.retry)), Manifest
        )

    def publish(self, key: str, manifest: Manifest, path: Path, cancel: Event) -> None:
        """
        Stream a tar.gz once and retain immutable native-digest metadata for safe retries.

        Args:
            key (str): Immutable manifest object name.
            manifest (Manifest): Already checked native metadata.
            path (Path): Persistent, verified native file.
            cancel (Event): Cooperative shutdown request.

        Returns:
            None: Both archive and manifest are durably available.

        Raises:
            BackupError: An existing object has different attempt metadata.
        """
        encoded = json.dumps(codec.unstructure(manifest), sort_keys=True).encode()
        metadata = {
            "native-sha256": manifest.sha256,
            "native-size": str(manifest.size),
            "manifest-sha256": hashlib.sha256(encoded).hexdigest(),
        }
        blob = self.blob(manifest.archive)
        if blob.exists(timeout=15, retry=self.retry):
            blob.reload(timeout=15, retry=self.retry)
            if blob.metadata != metadata:
                raise BackupError("Existing immutable archive differs from the reserved attempt")
        else:
            blob.metadata = metadata
            with blob.open(
                "wb", chunk_size=8388608, if_generation_match=0, timeout=15, retry=self.retry, content_type="application/gzip"
            ) as output:
                with tarfile.open(fileobj=output, mode="w|gz") as archive:
                    info = tarfile.TarInfo("manifest.json")
                    info.size = len(encoded)
                    archive.addfile(info, io.BytesIO(encoded))
                    info = tarfile.TarInfo("database.native")
                    info.size = manifest.size
                    with path.open("rb") as native:
                        reader = CheckedReader(native, cancel)
                        archive.addfile(info, reader)
                        if reader.digest.hexdigest() != manifest.sha256 or cancel.is_set():
                            raise BackupError("Native file changed or upload was cancelled before publication")
            blob.reload(timeout=15, retry=self.retry)
            if blob.metadata != metadata or not blob.size:
                raise BackupError("Uploaded archive metadata failed verification")
        target = self.blob(key)
        try:
            target.upload_from_string(encoded, content_type="application/json", if_generation_match=0, timeout=15, retry=self.retry)
        except PreconditionFailed:
            if target.download_as_bytes(timeout=15, retry=self.retry) != encoded:
                raise BackupError("Existing immutable manifest differs from its attempt") from None

    def extract(self, manifest: Manifest, path: Path, cancel: Event) -> None:
        """
        Extract exactly the declared native payload without accepting filesystem paths from tar members.

        Args:
            manifest (Manifest): Validated expected archive identity and size.
            path (Path): Caller-owned exclusive destination on persistent staging.
            cancel (Event): Cooperative shutdown request.

        Returns:
            None: Size, metadata and native SHA-256 match the selected manifest.

        Raises:
            BackupError: Archive entries, declared metadata or payload digest differ.
            InterruptedError: Download was cancelled.
        """
        seen: set[str] = set()
        digest = hashlib.sha256()
        with self.blob(manifest.archive).open("rb", chunk_size=8388608, timeout=15, retry=self.retry) as incoming:
            with tarfile.open(fileobj=incoming, mode="r|gz") as archive:
                for item in archive:
                    if not item.isfile() or item.name not in ("manifest.json", "database.native") or item.name in seen:
                        raise BackupError("Archive contains an unexpected or repeated entry")
                    seen.add(item.name)
                    stream = archive.extractfile(item)
                    if stream is None:
                        raise BackupError("Archive entry lacks a payload")
                    with stream:
                        if item.name == "manifest.json":
                            if item.size > 1048576 or codec.structure(json.loads(stream.read(1048577)), Manifest) != manifest:
                                raise BackupError("Archive manifest differs from the selected chain")
                        else:
                            if item.size != manifest.size:
                                raise BackupError("Archive native size differs from its manifest")
                            with path.open("xb") as output:
                                while block := stream.read(1048576):
                                    if cancel.is_set():
                                        raise InterruptedError("Archive download cancelled")
                                    digest.update(block)
                                    output.write(block)
        if seen != {"manifest.json", "database.native"} or digest.hexdigest() != manifest.sha256:
            raise BackupError("Archive payload is incomplete or has a different digest")
