-- CalDAV: what a calendar app sees of each calendar. A "resource" is one .ics object: an event, or a
-- series with its changed occurrences, that is every row of `events` with one (calendar_id, uid).
--
-- Triggers on `events` keep this up to date whoever writes (the API, CalDAV, the synchronization with
-- a provider, the refresh of an import), so that an app can ask only for what changed (RFC 6578).

-- The revision counter of each calendar: its sync token.
CREATE TABLE cerebro_calendar.dav_collections (
    calendar_id  UUID PRIMARY KEY REFERENCES cerebro_calendar.calendars(id) ON DELETE CASCADE,
    rev          BIGINT NOT NULL
);

CREATE TABLE cerebro_calendar.dav_resources (
    calendar_id  UUID NOT NULL REFERENCES cerebro_calendar.calendars(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,     -- the last segment of its address
    uid          TEXT NOT NULL,     -- events.uid of its rows
    ics_uid      TEXT NOT NULL,     -- the UID apps see; kept when a provider renames the event
    rev          BIGINT NOT NULL,   -- revision of the calendar at its last change: also its ETag
    deleted      BOOLEAN NOT NULL DEFAULT false,
    raw          TEXT,              -- the object as an app last sent it, with what cerebro does not model
    base         JSONB,             -- the fields of its rows when `raw` was stored
    PRIMARY KEY (calendar_id, name)
);
CREATE UNIQUE INDEX dav_resources_uid_idx ON cerebro_calendar.dav_resources (calendar_id, uid) WHERE NOT deleted;
CREATE INDEX dav_resources_rev_idx ON cerebro_calendar.dav_resources (calendar_id, rev);

CREATE FUNCTION cerebro_calendar.dav_bump(p_calendar UUID) RETURNS BIGINT LANGUAGE sql AS $$
    INSERT INTO cerebro_calendar.dav_collections AS c (calendar_id, rev) VALUES (p_calendar, 1)
    ON CONFLICT (calendar_id) DO UPDATE SET rev = c.rev + 1
    RETURNING rev
$$;

-- Records that the rows of (calendar, uid) changed, appeared or went away.
CREATE FUNCTION cerebro_calendar.dav_touch(p_calendar UUID, p_uid TEXT) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM cerebro_calendar.calendars WHERE id = p_calendar) THEN
        RETURN;  -- the calendar is being deleted with its events
    END IF;
    IF EXISTS (SELECT 1 FROM cerebro_calendar.events WHERE calendar_id = p_calendar AND uid = p_uid) THEN
        UPDATE cerebro_calendar.dav_resources SET rev = cerebro_calendar.dav_bump(p_calendar)
            WHERE calendar_id = p_calendar AND uid = p_uid AND NOT deleted;
        IF FOUND THEN RETURN; END IF;
        -- back again: under the address it had
        UPDATE cerebro_calendar.dav_resources SET deleted = false, ics_uid = p_uid, rev = cerebro_calendar.dav_bump(p_calendar)
            WHERE calendar_id = p_calendar AND name = (
                SELECT name FROM cerebro_calendar.dav_resources
                WHERE calendar_id = p_calendar AND uid = p_uid AND deleted ORDER BY rev DESC LIMIT 1);
        IF FOUND THEN RETURN; END IF;
        INSERT INTO cerebro_calendar.dav_resources (calendar_id, name, uid, ics_uid, rev)
            VALUES (p_calendar, gen_random_uuid()::text || '.ics', p_uid, p_uid, cerebro_calendar.dav_bump(p_calendar));
    ELSE
        UPDATE cerebro_calendar.dav_resources
            SET deleted = true, raw = NULL, base = NULL, rev = cerebro_calendar.dav_bump(p_calendar)
            WHERE calendar_id = p_calendar AND uid = p_uid AND NOT deleted;
    END IF;
END $$;

CREATE FUNCTION cerebro_calendar.dav_events_changed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        PERFORM cerebro_calendar.dav_touch(NEW.calendar_id, NEW.uid);
        RETURN NULL;
    END IF;
    IF TG_OP = 'DELETE' THEN
        PERFORM cerebro_calendar.dav_touch(OLD.calendar_id, OLD.uid);
        RETURN NULL;
    END IF;
    -- Only what an app can see counts: not the bookkeeping of the synchronization, nor the colour.
    IF ROW(OLD.calendar_id, OLD.uid, OLD.recurrence_id, OLD.title, OLD.description, OLD.location, OLD.all_day,
           OLD.start_at, OLD.end_at, OLD.start_date, OLD.end_date, OLD.timezone, OLD.rrule, OLD.exdates,
           OLD.reminder_minutes, OLD.cancelled, OLD.remote_raw)
       IS NOT DISTINCT FROM
       ROW(NEW.calendar_id, NEW.uid, NEW.recurrence_id, NEW.title, NEW.description, NEW.location, NEW.all_day,
           NEW.start_at, NEW.end_at, NEW.start_date, NEW.end_date, NEW.timezone, NEW.rrule, NEW.exdates,
           NEW.reminder_minutes, NEW.cancelled, NEW.remote_raw) THEN
        RETURN NULL;
    END IF;
    IF OLD.calendar_id = NEW.calendar_id AND OLD.uid <> NEW.uid THEN
        -- A provider gave the event its own UID: same object, same address.
        UPDATE cerebro_calendar.dav_resources r SET uid = NEW.uid
            WHERE r.calendar_id = OLD.calendar_id AND r.uid = OLD.uid AND NOT r.deleted
              AND NOT EXISTS (SELECT 1 FROM cerebro_calendar.events WHERE calendar_id = OLD.calendar_id AND uid = OLD.uid)
              AND NOT EXISTS (SELECT 1 FROM cerebro_calendar.dav_resources o
                              WHERE o.calendar_id = NEW.calendar_id AND o.uid = NEW.uid AND NOT o.deleted);
        -- Nothing an app sees changed with the name alone: the ETag it holds stays good.
        IF FOUND AND to_jsonb(OLD) - ARRAY['uid', 'dirty', 'local_changed_at', 'remote_id', 'remote_etag',
                                          'remote_ref', 'remote_base', 'color', 'updated_at']
                   = to_jsonb(NEW) - ARRAY['uid', 'dirty', 'local_changed_at', 'remote_id', 'remote_etag',
                                          'remote_ref', 'remote_base', 'color', 'updated_at'] THEN
            RETURN NULL;
        END IF;
    ELSIF OLD.calendar_id <> NEW.calendar_id THEN
        -- Moved: what the app sent goes with it.
        INSERT INTO cerebro_calendar.dav_resources (calendar_id, name, uid, ics_uid, rev, raw, base)
            SELECT NEW.calendar_id, gen_random_uuid()::text || '.ics', NEW.uid, r.ics_uid, 0, r.raw, r.base
            FROM cerebro_calendar.dav_resources r
            WHERE r.calendar_id = OLD.calendar_id AND r.uid = OLD.uid AND NOT r.deleted
              AND EXISTS (SELECT 1 FROM cerebro_calendar.calendars WHERE id = NEW.calendar_id)
              AND NOT EXISTS (SELECT 1 FROM cerebro_calendar.dav_resources o
                              WHERE o.calendar_id = NEW.calendar_id AND o.uid = NEW.uid AND NOT o.deleted);
    END IF;
    IF (OLD.calendar_id, OLD.uid) IS DISTINCT FROM (NEW.calendar_id, NEW.uid) THEN
        PERFORM cerebro_calendar.dav_touch(OLD.calendar_id, OLD.uid);
    END IF;
    PERFORM cerebro_calendar.dav_touch(NEW.calendar_id, NEW.uid);
    RETURN NULL;
END $$;

-- Deferred to the commit: the counter of a calendar is then locked last and only for a moment, and
-- revisions become visible in order.
CREATE CONSTRAINT TRIGGER events_dav AFTER INSERT OR UPDATE OR DELETE ON cerebro_calendar.events
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION cerebro_calendar.dav_events_changed();

-- The events that exist already. An event created here is named after itself.
INSERT INTO cerebro_calendar.dav_resources (calendar_id, name, uid, ics_uid, rev)
    SELECT calendar_id, id::text || '.ics', uid, uid, row_number() OVER (PARTITION BY calendar_id ORDER BY created_at, id)
    FROM (SELECT DISTINCT ON (calendar_id, uid) calendar_id, uid, id, created_at
          FROM cerebro_calendar.events ORDER BY calendar_id, uid, (recurrence_id <> ''), created_at) e;
INSERT INTO cerebro_calendar.dav_collections (calendar_id, rev)
    SELECT calendar_id, max(rev) FROM cerebro_calendar.dav_resources GROUP BY calendar_id;
