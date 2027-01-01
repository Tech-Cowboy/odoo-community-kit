-- Odoo runs this when a copy of the database is neutralized. In a copy, texts are only practice.
UPDATE res_company
   SET notice_texts = 'practice'
 WHERE notice_texts = 'on';
