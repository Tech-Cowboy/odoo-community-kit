def migrate(cr, version):
    """Before this version, managers could read answers that were never sent: "Go on without answers" showed them. Now it is stored whether somebody
    sent theirs. For what is there already, the message says so that went to the manager then: it is the only one about a review that comes from
    the person themselves. Without it, the answers belong to them alone again."""
    cr.execute("""
        UPDATE staff_review review SET sent = TRUE
          FROM hr_employee person
         WHERE person.id = review.employee_id AND review.state IN ('ready', 'done')
           AND EXISTS (SELECT 1 FROM mail_message said WHERE said.model = 'staff.review' AND said.res_id = review.id AND said.create_uid = person.user_id)
    """)
