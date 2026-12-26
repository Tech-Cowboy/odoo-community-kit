-- Odoo runs this when a copy of the database is neutralized. There, texts are only practice again, also if the copy gets a key for a test database of Enterprise.
DELETE FROM ir_config_parameter
 WHERE key = 'bridge_texts.live';
