-- Expected ticks table schema for Simulation mode
-- Adjust column names in config/settings.yaml if your table differs.

CREATE TABLE IF NOT EXISTS ticks (
    id          BIGSERIAL PRIMARY KEY,
    symbol      VARCHAR(16) NOT NULL,
    ts          TIMESTAMPTZ NOT NULL,
    price       DOUBLE PRECISION NOT NULL,
    size        DOUBLE PRECISION NOT NULL,
    side        VARCHAR(8),          -- optional: buy | sell
    bid         DOUBLE PRECISION,    -- optional
    ask         DOUBLE PRECISION     -- optional
);

CREATE INDEX IF NOT EXISTS idx_ticks_symbol_ts ON ticks (symbol, ts);

-- Example seed (ES)
-- INSERT INTO ticks (symbol, ts, price, size, side) VALUES
--   ('ES', '2025-01-15 14:30:00+00', 5200.25, 10, 'buy'),
--   ('ES', '2025-01-15 14:30:01+00', 5200.50, 5, 'sell');
