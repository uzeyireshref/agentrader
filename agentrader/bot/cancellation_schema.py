"""Schema declaration shared by cancellation entry points."""

V2_CANCELLATIONS_DDL = '''CREATE TABLE IF NOT EXISTS v2_cancellations (
            command_id TEXT PRIMARY KEY, body TEXT NOT NULL, state TEXT NOT NULL)'''
