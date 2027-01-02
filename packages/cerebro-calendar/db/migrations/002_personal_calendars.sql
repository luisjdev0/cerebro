-- Calendars are personal, so a feed holds its owner's calendars and nobody else's: the choice to add
-- what belongs to others goes away. Dates of other modules follow their own access rules.
ALTER TABLE cerebro_calendar.feeds DROP COLUMN include_others;
