"""
Parse runtime inputs once and keep secret-bearing settings out of representations.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Literal

from attrs import field, frozen


@frozen
class Settings:
    """
    Configure a queued API or SQL collector process.

    Attributes:
        sql_server (str): Configured writable SQL endpoint.
        sql_password (str): Selected role credential, confined to memory.
        sql_user (str): SQL login selected by the runtime role.
        brokers (str): Kafka bootstrap endpoints.
        topic (str): Admitted order topic.
        dead_letter_topic (str): Bounded invalid-envelope diagnostics topic.
        group (str): Collector group identity.
        kafka_security (str): SSL in deployment or explicit local PLAINTEXT.
        kafka_ca (str): PEM certificate authority.
        kafka_certificate (str): Selected Kafka user's PEM certificate.
        kafka_key (str): Selected Kafka user's PEM key.
        cache_host (str): Dragonfly service endpoint.
        cache_port (int): Cache TCP listener.
        cache_password (str): Optional cache credential.
        cache_ttl (int): Catalog freshness interval in seconds.
        bind_address (str): API or collector metrics listener interface.
        port (int): HTTP listener port.
        threads (int): Business-request ceiling; the HTTP runtime adds one operational worker.
        trust_sql_certificate (bool): Explicit fixture certificate trust switch.
        stack (str): Logical telemetry deployment scope.
    """

    sql_server: str
    sql_password: str = field(repr=False)
    sql_user: str
    brokers: str
    topic: str = "orders"
    dead_letter_topic: str = "orders-invalid"
    group: str = "outsystems-collectors"
    kafka_security: str = "SSL"
    kafka_ca: str = field(default="", repr=False)
    kafka_certificate: str = field(default="", repr=False)
    kafka_key: str = field(default="", repr=False)
    cache_host: str = "dragonfly"
    cache_port: int = 6379
    cache_password: str = field(default="", repr=False)
    cache_ttl: int = 2
    bind_address: str = "0.0.0.0"
    port: int = 8080
    threads: int = 2
    trust_sql_certificate: bool = False
    stack: str = "outsystems"

    @classmethod
    def read(cls, source: Mapping[str, str], role: Literal["api", "consumer", "bootstrap"]) -> Settings:
        """
        Resolve explicit inputs at the process boundary.

        Args:
            source (Mapping[str, str]): Owning package environment snapshot.
            role (Literal["api", "consumer", "bootstrap"]): Credential and lifecycle selection.

        Returns:
            Settings: Validated immutable runtime configuration.

        Raises:
            ValueError: Required endpoints, credentials, bounds or TLS inputs are invalid.
        """
        password = source.get("SQL_ADMIN_PASSWORD" if role == "bootstrap" else "SQL_PASSWORD", "")
        server = source.get("SQL_SERVER", "")
        brokers = source.get("KAFKA_BOOTSTRAP_SERVERS", "")
        if not server or not password or (role != "bootstrap" and not brokers):
            raise ValueError("SQL credentials and runtime Kafka endpoints are required")
        security = source.get("KAFKA_SECURITY_PROTOCOL", "SSL")
        if security not in {"SSL", "PLAINTEXT"}:
            raise ValueError("Kafka requires SSL or an explicit local PLAINTEXT fixture")
        result = cls(
            sql_server=server,
            sql_password=password,
            sql_user="sa" if role == "bootstrap" else "relay_" + ("read" if role == "api" else "write"),
            brokers=brokers,
            topic=source.get("KAFKA_TOPIC", "orders"),
            dead_letter_topic=source.get("KAFKA_DEAD_LETTER_TOPIC", "orders-invalid"),
            group=source.get("KAFKA_GROUP_ID", "outsystems-collectors"),
            kafka_security=security,
            kafka_ca=source.get("KAFKA_SSL_CA_PEM", ""),
            kafka_certificate=source.get("KAFKA_SSL_CERT_PEM", ""),
            kafka_key=source.get("KAFKA_SSL_KEY_PEM", ""),
            cache_host=source.get("CACHE_HOST", "dragonfly"),
            cache_port=int(source.get("CACHE_PORT", "6379")),
            cache_password=source.get("CACHE_PASSWORD", ""),
            cache_ttl=int(source.get("CACHE_TTL_SECONDS", "2")),
            bind_address=source.get("OUTSYSTEMS_BIND_ADDRESS", "0.0.0.0"),
            port=int(source.get("PORT", "8080")),
            threads=int(source.get("OUTSYSTEMS_HTTP_THREADS", "2")),
            trust_sql_certificate=source.get("SQL_TRUST_SERVER_CERTIFICATE", "false") == "true",
            stack=source.get("OUTSYSTEMS_STACK", "outsystems"),
        )
        if not (
            1 <= result.port <= 65535 and 1 <= result.cache_port <= 65535 and 1 <= result.cache_ttl <= 30 and 1 <= result.threads <= 16
        ):
            raise ValueError("Listener, freshness or worker bounds are invalid")
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", result.stack):
            raise ValueError("The telemetry stack requires a bounded logical label")
        if role != "bootstrap" and security == "SSL" and not (result.kafka_ca and result.kafka_certificate and result.kafka_key):
            raise ValueError("Kafka SSL requires the role's CA, certificate and key")
        return result

    def kafka(self) -> dict[str, str | int | bool]:
        """
        Project shared Confluent client settings without reading ambient inputs.

        Returns:
            dict[str, str | int | bool]: Bounded transport and optional TLS parameters.
        """
        result: dict[str, str | int | bool] = {
            "bootstrap.servers": self.brokers,
            "security.protocol": self.kafka_security,
            "socket.timeout.ms": 3000,
            "log_level": 0,
        }
        if self.kafka_security == "SSL":
            result.update({"ssl.ca.pem": self.kafka_ca, "ssl.certificate.pem": self.kafka_certificate, "ssl.key.pem": self.kafka_key})
        return result

    def sql(self, database: str = "outsystems") -> str:
        """
        Quote ODBC values so punctuation stays inside the configured value.

        Args:
            database (str): Selected bootstrap or application database.

        Returns:
            str: Secret-bearing connection string used only by the SQL adapter.
        """
        values = {
            "Server": self.sql_server,
            "Database": database,
            "UID": self.sql_user,
            "PWD": self.sql_password,
            "Encrypt": "yes",
            "TrustServerCertificate": "yes" if self.trust_sql_certificate else "no",
        }
        return ";".join(key + "={" + value.replace("}", "}}") + "}" for key, value in values.items())
