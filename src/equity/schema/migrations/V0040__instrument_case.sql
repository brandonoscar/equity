-- A recorded document's court case, matched by the case number its index prints
-- (equity.case_links, rule case_link.exact_case_number). docs/definitions.md defines every
-- column. The recorder's index text gives a case number (config/case_links.yaml: the pattern
-- and the court's format); a link is written only where it equals, character for character,
-- the case_number_norm of a court_case of a court listed for the recorder's county, filed on
-- or before the document's recording date. Both rows are cited by row_id.
CREATE TABLE instrument_case (
    row_id               VARCHAR PRIMARY KEY,
    rule_id              VARCHAR NOT NULL CHECK (rule_id <> ''),
    rule_version         VARCHAR NOT NULL CHECK (rule_version <> ''),
    computed_on          DATE NOT NULL,
    instrument_uid       VARCHAR NOT NULL CHECK (instrument_uid <> ''),
    instrument_source_id VARCHAR NOT NULL CHECK (instrument_source_id <> ''),
    instrument_row_id    VARCHAR NOT NULL CHECK (instrument_row_id <> ''),
    county_fips          VARCHAR NOT NULL CHECK (length(county_fips) = 5),
    recorded_on          DATE NOT NULL,
    case_number_text     VARCHAR NOT NULL CHECK (case_number_text <> ''),  -- index text read
    case_number_norm     VARCHAR NOT NULL CHECK (case_number_norm <> ''),  -- in the court's form
    case_uid             VARCHAR NOT NULL CHECK (case_uid <> ''),
    case_source_id       VARCHAR NOT NULL CHECK (case_source_id <> ''),
    case_row_id          VARCHAR NOT NULL CHECK (case_row_id <> ''),
    court_id             VARCHAR NOT NULL CHECK (court_id <> ''),
    case_filed_on        DATE
);
