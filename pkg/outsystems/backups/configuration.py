"""
Resolve database backup inputs from the package-owned process snapshot.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from attrs import field, frozen

if TYPE_CHECKING:
    from collections.abc import Mapping


@frozen
class BackupSettings:
    """
    Own one immutable backup or restore configuration.

    Attributes:
        bucket (str): Private Cloud Storage bucket, supplied at deployment.
        prefix (str): Isolated object prefix for this database chain.
        database (str): Database selected by the SQL administrator.
        server (str): SQL SDK endpoint.
        username (str): Backup or restore SQL principal.
        password (str): Secret-bearing SQL credential.
        spool (Path): Persistent directory mounted at the same path in both pods.
        trust_certificate (bool): Explicit development certificate-trust override.
        timeout (int): Native SQL statement timeout in seconds.
        max_bytes (int): Maximum admitted native backup size.
    """

    bucket: str
    prefix: str
    database: str
    server: str
    username: str
    password: str = field(repr=False)
    spool: Path
    trust_certificate: bool
    timeout: int
    max_bytes: int

    @classmethod
    def read(cls, source: Mapping[str, str], action: str = "dump") -> BackupSettings:
        """
        Validate one centralized environment snapshot before opening dependencies.

        Args:
            source (Mapping[str, str]): Package-owned environment snapshot.
            action (str): Selected command, determining its dependency requirements.

        Returns:
            BackupSettings: Checked operational configuration.

        Raises:
            ValueError: Required values or bounded numeric inputs are invalid.
        """
        result = cls(
            source.get("OUTSYSTEMS_BACKUP_BUCKET", ""),
            source.get("OUTSYSTEMS_BACKUP_PREFIX", "database"),
            source.get("SQL_DATABASE", "outsystems"),
            source.get("SQL_SERVER", ""),
            source.get("SQL_USER", "sa"),
            source.get("SQL_PASSWORD", ""),
            Path(source.get("OUTSYSTEMS_BACKUP_SPOOL", "/var/opt/mssql/backup")),
            source.get("SQL_TRUST_SERVER_CERTIFICATE", "false").lower() == "true",
            int(source.get("OUTSYSTEMS_BACKUP_TIMEOUT_SECONDS", "3600")),
            int(source.get("OUTSYSTEMS_BACKUP_MAX_BYTES", "34359738368")),
        )
        if (
            (action != "prepare" and not result.bucket)
            or (action != "inspect" and not all((result.database, result.server, result.username, result.password)))
            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9/_-]{0,180}", result.prefix)
            or result.prefix.endswith("/")
            or ".." in result.prefix
            or not result.spool.is_absolute()
            or not 1 <= result.timeout <= 14400
            or not 1 <= result.max_bytes <= 1099511627776
            or len(result.database) > 128
        ):
            raise ValueError("Backup inputs require a private bucket, SQL credentials, absolute spool and bounded limits")
        return result

    def connection_string(self) -> str:
        """
        Quote secret-bearing SQL values for a master connection.

        Returns:
            str: Connection string retained in memory by the SQL SDK.
        """
        values = {
            "Server": self.server,
            "Database": "master",
            "UID": self.username,
            "PWD": self.password,
            "Encrypt": "yes",
            "TrustServerCertificate": "yes" if self.trust_certificate else "no",
        }
        return ";".join(key + "={" + value.replace("}", "}}") + "}" for key, value in values.items())
