-- Odoo runs this when a copy of the database is made safe. The copy must neither write to the place of the real backups, nor clear them away.
DELETE FROM ir_config_parameter WHERE key LIKE 'nightly_backup.%';
-- The secret key and the passphrase are typed on the settings page, which is a transient record. Its row lingers in this table until Odoo
-- clears it away, so a copy could carry the real secret out. Empty the whole scratch table here; nothing of worth is kept in it.
DELETE FROM res_config_settings;
