-- The land as the assessment roll describes it ("OAK PARK BLK 2 L 14"), as printed, on the parcel
-- row of that roll. Null where the source does not publish it or its adapter does not read it.
-- A recorder that prints only the lot can be tied to a parcel by it (equity.county_guides).
-- It counts in fact_hash only where it is filled, so rows stored before this step keep theirs
-- (FactTable.hashed_if_filled).
ALTER TABLE parcel ADD COLUMN legal_desc_raw VARCHAR;
