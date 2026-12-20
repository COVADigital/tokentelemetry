"""Open an OpenCode database so that version 2's tables read like the ones before it.

OpenCode 2 keeps sessions in ``session_v2``, messages in ``session_message`` and the
pieces of a reply in ``session_part``, or inside the message when that is switched
off. Temporary views, which live in this connection only, give them the old names and
shapes, so the list, the trace and the links between sessions need no second reader.
While an upgrade is running both sets exist: a session is then read from the new one.
"""
import sqlite3

_V2 = """
CREATE TEMP VIEW session AS
  SELECT id, directory, title, time_created, time_updated, parent_id, model,
         json_object('input', tokens_input, 'output', tokens_output + tokens_reasoning,
                     'cached', tokens_cache_read, 'cache_creation', tokens_cache_write) AS usage_totals
  FROM main.session_v2 {old_sessions};
CREATE TEMP VIEW message AS
  SELECT id, session_id, time_created, json_object(
      'role', type, 'mode', json_extract(data, '$.agent'),
      'modelID', json_extract(data, '$.model.id'), 'providerID', json_extract(data, '$.model.providerID')) AS data
  FROM main.session_message WHERE type IN ('user', 'assistant') {old_messages};
CREATE TEMP VIEW opencode_piece AS
  SELECT m.id AS message_id, m.session_id, coalesce(json_extract(c.value, '$.time.created'), m.time_created) + c.key * 0.001 AS time_created, c.value AS data
  FROM main.session_message m, json_each(m.data, '$.content') c WHERE m.type = 'assistant' {split_parts};
CREATE TEMP VIEW part AS
  SELECT id AS message_id, session_id, time_created, json_object('type', 'text', 'text', json_extract(data, '$.text')) AS data
  FROM main.session_message WHERE type = 'user'
  UNION ALL
  SELECT message_id, session_id, time_created, CASE json_extract(data, '$.type') WHEN 'tool' THEN json_object(
      'type', 'tool', 'tool', json_extract(data, '$.name'), 'callID', json_extract(data, '$.id'),
      'state', json_patch(json_extract(data, '$.state'), json_object(
          'content', NULL, 'error', json_extract(data, '$.state.error.message'),
          'output', (SELECT group_concat(json_extract(t.value, '$.text'), char(10)) FROM json_each(data, '$.state.content') t)))) ELSE data END
  FROM opencode_piece
  UNION ALL
  SELECT id, session_id, coalesce(json_extract(data, '$.time.completed'), time_updated) + 0.999,
         json_object('type', 'step-finish', 'tokens', json_extract(data, '$.tokens'))
  FROM main.session_message WHERE type = 'assistant' AND json_extract(data, '$.tokens') IS NOT NULL {old_parts};
"""
_NOT_MOVED = "NOT IN (SELECT id FROM main.session_v2)"


def connect(uri: str) -> sqlite3.Connection:
    conn = sqlite3.connect(uri, uri=True, timeout=1.0)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM main.sqlite_master WHERE type = 'table'")}
        if not {"session_v2", "session_message"} <= tables:
            return conn
        old = {"session", "message", "part"} <= tables
        columns = {r[1] for r in conn.execute("PRAGMA main.table_info(session)")} if old else set()
        pick = ", ".join(c if c in columns else "NULL" for c in ("parent_id", "model"))
        conn.executescript(_V2.format(
            split_parts="UNION ALL SELECT message_id, session_id, time_created + ordinal * 0.001, data FROM main.session_part" if "session_part" in tables else "",
            old_sessions=f"UNION ALL SELECT id, directory, title, time_created, time_updated, {pick}, NULL FROM main.session WHERE id {_NOT_MOVED}" if old else "",
            old_messages=f"UNION ALL SELECT id, session_id, time_created, data FROM main.message WHERE session_id {_NOT_MOVED}" if old else "",
            old_parts=f"UNION ALL SELECT message_id, session_id, time_created, data FROM main.part WHERE session_id {_NOT_MOVED}" if old else ""))
        return conn
    except BaseException:
        conn.close()
        raise
