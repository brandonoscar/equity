-- Placeholder. V0040 is reserved for branch data/env-designations (EPA sites, opportunity
-- zones, wetlands), which was still open when V0041 (oil and gas wells) was written.
-- Migration versions must be contiguous, so this no-op keeps V0041 loadable on its own.
-- When data/env-designations merges, DELETE THIS FILE in favour of its V0040 (and if that
-- V0040 rebuilds `source`, add its kinds to the list in V0041's rebuild).
SELECT 1;
