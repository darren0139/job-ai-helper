"""Local browser bridge port preferences, independent of pairing tokens."""
from __future__ import annotations

from dataclasses import dataclass
from database import browser_bridge_settings as pairing_settings

DEFAULT_PREFERRED_PORT = 8765
FALLBACK_COUNT = 10


def validate_port(port: int) -> int:
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("Bridge port must be an integer from 1 to 65535.")
    return port


@dataclass(frozen=True)
class BridgePortPreferences:
    preferred_port: int = DEFAULT_PREFERRED_PORT
    allow_fallback: bool = True
    last_port: int | None = None


def candidate_ports(preferences: BridgePortPreferences, *, remember: bool = True) -> list[int]:
    preferred = validate_port(preferences.preferred_port)
    ports = [preferred]
    if preferences.allow_fallback:
        ports.extend(range(preferred + 1, min(65535, preferred + FALLBACK_COUNT) + 1))
        # At the upper boundary, use preceding ports to retain a bounded range.
        if len(ports) < FALLBACK_COUNT + 1:
            ports.extend(range(preferred - 1, max(0, preferred - (FALLBACK_COUNT + 1 - len(ports)) - 1), -1))
        if remember and preferences.last_port in ports:
            ports.remove(preferences.last_port)
            ports.insert(0, preferences.last_port)
    return ports


def _create_table(connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS browser_bridge_port_preferences (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            preferred_port INTEGER NOT NULL CHECK (preferred_port BETWEEN 1 AND 65535),
            allow_fallback INTEGER NOT NULL CHECK (allow_fallback IN (0, 1)),
            last_port INTEGER NOT NULL CHECK (last_port BETWEEN 1 AND 65535)
        )
    """)


def load_bridge_port_preferences() -> BridgePortPreferences:
    connection = pairing_settings._connect()
    try:
        _create_table(connection)
        row = connection.execute("SELECT preferred_port, allow_fallback, last_port FROM browser_bridge_port_preferences WHERE id = 1").fetchone()
        connection.commit()
        if row is None:
            return BridgePortPreferences()
        return BridgePortPreferences(int(row[0]), bool(row[1]), int(row[2]))
    finally:
        connection.close()


def save_bridge_port_preferences(preferences: BridgePortPreferences, actual_port: int) -> None:
    actual = validate_port(actual_port)
    if actual not in candidate_ports(preferences, remember=False):
        raise ValueError("Actual port is outside the chosen port policy.")
    connection = pairing_settings._connect()
    try:
        _create_table(connection)
        connection.execute("""
            INSERT INTO browser_bridge_port_preferences (id, preferred_port, allow_fallback, last_port)
            VALUES (1, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET preferred_port = excluded.preferred_port,
                allow_fallback = excluded.allow_fallback, last_port = excluded.last_port
        """, (preferences.preferred_port, int(preferences.allow_fallback), actual))
        connection.commit()
    finally:
        connection.close()
