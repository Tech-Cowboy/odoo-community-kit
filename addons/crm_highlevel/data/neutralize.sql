-- A copy of the database for tests must not write into the real GoHighLevel. It forgets the key, and can get one of its own.
UPDATE highlevel_account SET key = NULL, state = 'new', question = NULL;
