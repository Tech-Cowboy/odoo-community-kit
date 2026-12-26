def migrate(cr, version):
    """From this version on, it counts whether a text was practice when it was written. Those that wait right now were written before that, so
    the switch as it stands now decides."""
    cr.execute("""UPDATE staff_text SET practice = true WHERE state = 'waiting'
                  AND NOT EXISTS (SELECT FROM ir_config_parameter WHERE key = 'bridge_texts.live' AND value = 'True')""")
