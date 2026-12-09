CREATE TABLE IF NOT EXISTS parts (
  lcsc TEXT PRIMARY KEY,
  mpn TEXT NOT NULL DEFAULT '',
  manufacturer TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  package TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '',
  library_type TEXT NOT NULL DEFAULT 'Unknown',
  stock INTEGER,
  price_tiers_json TEXT NOT NULL DEFAULT '[]',
  datasheet_url TEXT,
  pin_count INTEGER,
  fetched_at TEXT NOT NULL,
  source_url TEXT
);
INSERT OR REPLACE INTO parts VALUES
('C25804','RC0603FR-0710KL','YAGEO','10k fixture resistor','0603','Resistors','Basic',123,'[{"qty":1,"usd":0.001}]','https://example.invalid/datasheet.pdf',2,'2026-01-01T00:00:00+00:00','https://example.invalid/provenance');
