-- Building and land facts as the assessment roll publishes them, on the parcel row of that
-- roll (so they are versioned with it). Null where the source does not publish the field.
--   year_built            the roll's actual year built (main or oldest building, as the source
--                         defines it)
--   effective_year_built  the roll's effective year built (an appraiser's age adjustment)
--   living_sqft           heated / living area in square feet, as published
--   building_count        number of buildings on the parcel, as published
--   residential_units     number of dwelling units, as published
--   land_sqft             land area in square feet, as published (not computed from geometry)
--   census_block          the census block the source assigns the parcel to, digits as
--                         published (the vintage is the source's; see its docs)

ALTER TABLE parcel ADD COLUMN year_built INTEGER;
ALTER TABLE parcel ADD COLUMN effective_year_built INTEGER;
ALTER TABLE parcel ADD COLUMN living_sqft BIGINT;
ALTER TABLE parcel ADD COLUMN building_count INTEGER;
ALTER TABLE parcel ADD COLUMN residential_units INTEGER;
ALTER TABLE parcel ADD COLUMN land_sqft BIGINT;
ALTER TABLE parcel ADD COLUMN census_block VARCHAR;
