`county_fips_2020.csv`: U.S. Census Bureau, 2020 national county FIPS codes
(https://www2.census.gov/geo/docs/reference/codes2020/national_county2020.txt), public domain.
Connecticut appears as its 8 legacy counties (the 2022 planning-region codes are not used here).

`nicknames.csv`: given names and their nicknames as `name1,relationship,name2` triplets
(`aaron,has_nickname,ron`), from https://github.com/carltonnorthern/nicknames (Old Dominion
University, Web Science and Digital Libraries Research Group), copied 2026-11-27 (sha256
prefix e6a4e5a55ca5b47a). License: Apache-2.0 as declared in that project's
`python/pyproject.toml` and its PyPI package `nicknames`; the repository itself carries no
LICENSE file. The list was first mined from the Center for African American Research
genealogy page (caagri.org/nicknames.html). Used by `equity.search_index` for nickname
expansion at query time (deterministic lookup, no model).

`company_forms.yml`: legal forms of companies (LLC = "limited liability company", NA =
"national association", ...), the English forms of 11 types selected from the company-type
table of fingerprints 1.3.1 (https://github.com/opensanctions/fingerprints), MIT License,
copyright OpenSanctions Datenbanken GmbH, Journalism Development Network, Inc. and Friedrich
Lindenberg; license text in `licenses/fingerprints-LICENSE.txt`. Used by `org_key` in
`equity.search_index` (fixed phrase removal, no model).

`given_names.txt` and `surnames.txt`: every first name (5,163) and the 20,000 most common surnames
of the 1990 census, names only, from the U.S. Census Bureau
(https://www2.census.gov/topics/genealogy/1990surnames/: `dist.female.first`, `dist.male.first`,
`dist.all.last`), copied 2026-12-30, public domain. Used by `equity.creditor_contacts` to tell a
person printed LAST FIRST from a business (fixed lookup, no model).
