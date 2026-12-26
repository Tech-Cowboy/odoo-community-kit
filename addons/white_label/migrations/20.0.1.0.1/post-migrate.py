def migrate(cr, version):
    """While the brand is in use, each company now remembers which color it had before. Until this version that was always Odoo's purple."""
    cr.execute("""
        UPDATE res_company company SET email_color_before = '#875A7B'
          FROM white_label brand
         WHERE brand.in_use AND lower(company.email_secondary_color) = lower(brand.mail_color)
    """)
