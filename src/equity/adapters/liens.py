"""Judgments, warrants and liens published as open datasets (Socrata, CKAN, ArcGIS layers, or
a plain .xlsx, .csv/.txt or HTML-table download), one YAML per source in config/liens/. Each
row becomes a recorded instrument (the lien), its parties (debtor and creditor, with
addresses) and, where the row names a lot or parcel, an instrument_parcel link, so the matcher
treats these exactly like recorder documents. A satisfaction date
becomes a RELEASE instrument that `releases` the lien.

Config keys:
  source_id, state, portal, dataset, where (optional base filter), order_by (default :id)
  api                 socrata (default), ckan (+ resource_id), arcgis (+ layer_url, no portal or
                      dataset) or xlsx (+ url: one workbook, read whole with python-calamine:
                      .xlsx, .xls, .xlsb or .ods; sheet = 0-based index in tab order, or
                      negative from the last tab (-1: the last);
                      header_row = 0-based row holding the column titles, default 0),
                      csv (+ url: one delimited text file; delimiter, default ',') or html
                      (+ url: one page; table = 0-based index of its <table>, default 0,
                      or all: every table under the first one's header, as one),
                      carto (+ carto: a Carto SQL API url, table; select and order_by are
                      columns, the date window is SQL on date_field) or
                      pdf (+ url, header: a text-based PDF list; the table starts at the line
                      whose first cell begins with `header`, columns split at its x positions;
                      or, with pdf_columns: {names, cuts, require}, cut at fixed x positions
                      (`cuts`: where each column after the first begins, for right-aligned or
                      two-line headers) and kept when each `require` column matches its regex;
                      wrap_around: the column whose long text wraps onto the line above its
                      row, or above and below it;
                      with `files`, cuts and require may each be keyed by file;
                      gap (with pdf_engine: pdfminer; default 1.0): how many font sizes of space
                      end a run, for cells that nearly touch;
                      panels: [[x0, x1], ...] reads a list set in side-by-side columns, each
                      with the same cuts counted from its x0)
                      or nd_cpt (+ url, cid: a North Dakota county on ndpropertytax.org, slices:
                      how many partitions its parcels are read in): the parcels with a tax past
                      its last due date (equity.adapters.nd_cpt_tax)
                      or listing (+ parser: a sale-listing page or report that is not a plain
                      table, read by equity.adapters.sale_listings.PARSERS[parser] (okcounties,
                      county_sales, jcso_pdf, ky_dtax) or parser json (+ rows_key; key_field: the
                      field that takes each key of an object of objects); url: the one
                      page (missing_page: empty reads a 404 as a county with no list),
                      or the platform's home when `sites` is given)
                      or xml (+ url, xml_row: one XML file, or a zip_member of one, whose records
                      are the elements named xml_row, each read from its attributes, as the
                      ISSG county auditor 'PublicRecords' extracts print them:
                      <Parcel_Transfer Parcel_Number="..." Date_Conveyed="..." />; a file that
                      declares a DTD is refused)
                      or gsa_export (+ url: a county's GSA Corp. records search, export: t (tax
                      accounts) or s (sales), search: {form field: value}: one search read
                      whole as CSV, or from its results pages with read: pages,
                      equity.adapters.gsa_search). With date_fields: [first,
                      last] (the form's date fields) one search per calendar year from
                      first_day (YYYY-MM-DD); without, one partition
                      or taxsifter (+ url: a county's TaxSifter assessor site, first_day): its
                      Sales Search, one search per calendar year
                      (equity.adapters.taxsifter)
                      or itax (+ url: a county's Tyler iTax site, slices: how many partitions its
                      account list is cut in): the accounts marked delinquent, with what is past
                      due (equity.adapters.itax)
                      or eagle_treasurer (+ url: a county's Tyler EagleWeb treasurer site,
                      prefixes: how its account numbers begin, slices): the accounts that owe
                      tax of past years (equity.adapters.eagle_treasurer)
                      or salt_lake_tax (+ url): Salt Lake County UT's delinquent list by first
                      letter (equity.adapters.salt_lake_tax)
                      or ut_tax_liens (+ url): the Utah courts' weekly files of state tax
                      warrants and releases (equity.adapters.ut_tax_liens)
                      or tn_trustee (+ url, entity: a county or city on tennesseetrustee.org):
                      its unpaid bills past March 1 (equity.adapters.tn_trustee)
                      or qpaybill (+ url, a South Carolina county's <name>.qpaybill.com):
                      its unpaid real estate bills by tax year (equity.adapters.qpaybill),
                      or wv_sheriff (+ url, districts [tax district codes], detail_from, parts
                      {district: n}: a large district read as n partitions): a West
                      Virginia sheriff's overdue tickets by district (equity.adapters.wv_sheriff),
                      or va_treasurer (+ url, accounts: the last account number seen, split_map:
                      see its parcel_id): a Virginia
                      treasurer's overdue tickets by account (equity.adapters.va_treasurer),
                      or nj_wipp (+ url, town: the municipality code, starts [the first tax
                      block of each partition], collector: whom the
                      tax is owed): a New Jersey town's tax sale certificates and overdue
                      tax (equity.adapters.nj_wipp)
  sites               listing: {key: county name | {county, urls}}: one site per county on one
                      platform, one partition each ({site: key}); every row gets `county` (the
                      county name, for county_name_field) and `listing_url` (the page it came
                      from). site_urls: the pages read for each site, '{site}' standing for the
                      key. A site {county, link: regex} instead reads the first document linked
                      on site_page ('{site}' standing for the key) whose href matches (no such
                      link: no rows, a list taken down); with all: true it reads every
                      document linked there on the page's own host (one notice per file; a
                      dead link is skipped),
                      and `page` is a page of its own instead of site_page; link_year:
                      {into, field, year} fills the date field `into` with `field`, or, on a
                      document that prints no date, with January 1 of the year in the file name (the
                      regex's first group: 'EXCESS_(26)'), and `year` with its year. A url
                      holding '{page}' is read for page 1, 2, ... until a page has no rows or
                      repeats the one before (at most max_pages, default 100)
  postback_grid       listing: the name of an ASP.NET grid on the page: its page 2, 3, ... are
                      read by posting the form back, as its page links do
  options             listing: {select, url, into, since}: the page at `url` has a drop-down (the
                      <select> with that name) whose options are the pages to read: `url` with
                      '{option}' = the option's value, its text read as a date into the field
                      `into`; dates before `since` are not read. Newest first
  latest_listing      listing: {key, date, first}: a sale listed again under a later date is one
                      sale: only the rows of each key's latest date are kept, and `first` is set
                      to the first date that listed it
  post                listing: {form field: value}: the page is read with a form POST of these
                      fields instead of a GET (a search button that answers with the whole list)
  row_key             listing: fields joined with '-' into the field `row_key`, set only when
                      every one of them is filled (a uid that never falls back to a partial key)
  lookup              listing: {url, parser, key, value, by, field}: a second file joined on:
                      each row's `field` is the `value` of the file's row whose `key` equals
                      the row's `by` (blank when none does), e.g. the PIN of a parcel the
                      list names by the county's own number
  join_fields         {name: {fields: [...], sep: ''}}: a derived field made by joining other
                      fields (blank when any part is blank), e.g. a parcel key that is a SWIS
                      code plus an SBL. optional: [fields] left out when blank (a NJ condo
                      qualifier); prefix: text put before the joined parts (a municipality code)
  difference_fields   {name: [field, field]}: a derived field, the first amount less the second
                      (billed less paid); blank when either is not an amount
  pdf_engine          pdf: builtin (default: equity.adapters.pdf_table's own reader) or pdfminer
                      (pdfminer.six, for fonts and encodings the built-in reader cannot decode);
                      the two can split text into runs differently, so a source switches only
                      after its rows are checked
  pdf_pages           pdf: {file: [first, last]}: read only these pages (from 1) of that file of
                      `files`, for a list inside a long meeting packet; pdfminer only
  pdf_drop_struck     pdf: true leaves out text with a line drawn through it (accounts crossed
                      out as paid, which read like any other); pdfminer only
  pdf_fields          pdf: {fields: {name: regex}, require: [names]}: a notice printed one per
                      file (a sheriff's sale notice), read as one row: each field is the
                      regex's first group in the document text, whose runs are joined line by
                      line with no space added inside a line (a word processor splits words
                      across runs and prints its own spaces); a file missing a required field
                      (a scan with no text layer) gives no row
  pdf_centered        pdf: a table whose cells are centred up and down on their row, so a wrapped
                      name starts above its own row (equity.adapters.pdf_centered has the
                      keys); a page that can be read more than one way raises
  pdf_blocks          pdf: {start, fields: {name: regex}, doc_fields, min_x, require}: a list
                      printed as labelled blocks ('Case: 123', 'Delinquent Owner: ...'), one
                      record per block: a block begins at each line matching `start` and runs to
                      the next; its lines' runs at x >= min_x (default all) are joined with
                      run_sep (default none, as pdf_fields: the producer prints its own spaces),
                      word_gap (points: a producer that prints a word, or part of one, per run
                      and no spaces: a run further than this from the one before starts a word),
                      its lines with line_sep (default ' '; e.g. ' // ' keeps one owner per
                      line apart), and each field is its regex's groups (those that matched,
                      space-joined) in that text; doc_fields are read the same way once from
                      the whole document text (the county or sale date of a notice) and put
                      on every row; a block missing a `require` field (default all fields)
                      is dropped. Layout options: columns (a regex: on each page the runs
                      matching it, e.g. a 'Prop No.' header repeated over each newspaper
                      column, give the columns' left edges, and lines are read column by
                      column; or the left edges themselves, [72, 324], where no text marks
                      them), columns_repeat (true: a page with no such run, the headings being
                      printed on the first page only, takes the edges of the page with the most),
                      a field's join: '-' joins its groups with '-' (a number printed in
                      pieces, '2026 - CP - 39 - 00459'), column_edges ([x, ...]:
                      left edges too, but min_x and regions then
                      count from the edge of the column a run is in), crop ([x0, x1]: runs
                      outside it are not read: a page's text layer can hold the clipped edge of
                      the page before it), columns_down (true: each
                      column is read through every page before
                      the next one, for blocks that a page break splits; doc_fields are then read
                      across the page), rotate (true: a page printed sideways, lines running down
                      the page; auto: whichever way gives more lines matching start, where a
                      list's files differ), pages (a regex: only pages whose text matches it are
                      read,
                      e.g. the unpaid-tax list inside a town's annual report), first_page
                      (N: the file's page N is read first and pages 1 to N-1 after the last, a
                      newspaper section saved out of order), drop_hyphens (true: a run that is
                      only '-' at the end of a line is the typesetter's hyphen in a broken word
                      and is not read), split_after (a regex: a line is cut after each match, for
                      records printed two to a line in a report whose text is one run per line),
                      squeeze ([fields]: spaces inside the value are dropped, a number printed in
                      pieces), drop (a
                      regex: lines matching it, e.g. a repeated header, are not read), carry
                      ({name: regex}: a section heading such as 'City of X'; each
                      block gets the groups of the last line matching it before the block's start,
                      and those lines are not read), regions ({name: [x0, x1]}: a block's runs
                      with x0 <= x < x1, lines joined with line_sep, as another text: a field
                      written {region, pattern} is read
                      from it), tight (region names whose lines are joined with nothing: an
                      amount too wide for its cell runs over, '$12,345.6' then '7'),
                      join_wrapped (true: a line whose text ends in a space ran
                      over onto the next, so the two are joined with a space),
                      runs_on (a regex: a line matching it is the first part of an entry that
                      ends on
                      the next line, so the two are one block, e.g. a long name whose
                      amount is printed on its second line),
                      last_line (a regex: the last line of a record; a line matching start
                      begins one only after such a line, dropped or not, so a name over two
                      lines stays whole; not with end),
                      end (a regex: a block closes at the line matching it, and the next line
                      opens the next one whatever it says, for records that end with their
                      amount and whose owner may take two lines; `start` opens the first.
                      Without `start` every line read is in a block (a parcel's total printed
                      under its owner and years), and lines after the last match, or above a
                      carry heading, are not a block),
                      doc_run_sep (run_sep for the text doc_fields read, default run_sep:
                      '' where a scanned cover page's text layer is one run per glyph) and
                      line_tolerance (points: how far below a line's first run another run may
                      sit and still be on it, for cells of one row set at uneven heights),
                      squeeze ([fields]: spaces inside these values are dropped, for a number
                      printed as several runs, '$1, 234 .50'),
                      keep_spaces (true: a fixed-width report printed as text lines, whose
                      spaces between columns are kept so fields can be cut by position) and
                      join_hyphens (true: newspaper columns that break words: 'JACK-' over 'SON'
                      reads JACKSON, and a number keeps its hyphen, '432-' over '174' = 432-174).
                      join_unindented (true: a report that starts every name with a space and
                      its overrun without one: a line with no leading space is joined to the
                      line above with a space, not line_sep; needs pdf_engine pdfminer) and
                      stream (true: each run is a line, in the order the file draws them, not by
                      position: a table whose rows are drawn cell by cell, some pages with a hidden
                      shifted copy under the text; the copy's rows then repeat the same uid),
                      end (a regex, in place of start): the block ends with the line matching
                      it (a parcel's total printed under its owner and years), and the next
                      line read begins the next one; lines after the last match, or above a
                      carry heading, are not a block,
                      end_spans (true: `end` is matched on the open block's lines so far, read as
                      the block's text is, for a record whose closing values print on different
                      lines or whose end is broken over two; a carry heading closes a block too),
                      full_line (a number of characters: in a value read over several lines,
                      a line that with the next line's first word reaches it ran on and is
                      joined with a space; after a shorter one line_sep stays, so a second
                      owner printed under the first can be split off with parties' split),
                      a field's unwrap: true reads its line_sep as a space (a name printed over
                      two lines; unwrap: true beside the fields does it for all), word_gap (points:
                      runs further apart are separate words),
                      one_line (with full_line: fields whose lines are always joined with a
                      space, e.g. a city printed over two lines),
                      line_tolerance (points, default 2: how far below a line's first run
                      another run still belongs to the line, for a stamp such as 'Redeemed'
                      set a little above the line it marks)
  pdf_costs           pdf: {id, parcel, parcel_max_x, address_max_x, cost_min_x, total_min_x}: a
                      scanned cost schedule (a city's assessment for nuisance abatement) whose
                      text layer can misread a digit. A row is the line of a `$` total at
                      x >= total_min_x, kept only when the two amounts before it (x >=
                      cost_min_x) add up to it; `id` and `parcel` are the regex matches nearest
                      that line (6 and 14 points at most; the parcel left of parcel_max_x),
                      and a row missing either is dropped. Fields: file, id, parcel,
                      address (what follows the id, left of address_max_x), amount
  html_blocks         html: {names, require}: a list printed as paragraphs, one record per <p>
                      with one value per <br>-separated line; a paragraph with exactly
                      len(names) lines whose `require` columns match their regexes is a row;
                      tag (default p): the element that holds one record, e.g. li
  text_blocks         html: {start, fields, require}: notices printed one after another with no
                      table. The page's text (tags dropped, spaces collapsed) is cut before
                      every match of `start`; `fields` maps each column to a regex (its first
                      group that matched, blank when none did), and a block is a row when every
                      column of `require` (default: all) is filled
  html_tables         html: {names, require}: a list printed as many tables of one layout (one
                      a month, under a heading row): the rows of every table on the page that
                      have len(names) cells and whose `require` columns match their regexes
  html_lines          html: {names, line}: a list printed as fixed-width text in <pre> blocks,
                      one record a line; `line` is a regex with one group per name, and a
                      line that is not blank and does not match raises: none is left out
  header_names        file apis: the columns' field names, in order, in place of the header row's
                      own text (a merged 'Address' heading over a number and a street column
                      leaves the second one nameless, and a nameless column is dropped)
  headerless          file apis: true when the file has no header row, so its first row is data
                      (with header_names)
  html_text_rows      html: {names, row, more}: a list typed as spaced text, one record per
                      line that `row` matches (one group per name); the lines right after it
                      that `more` matches continue its first column
  fill_down           file apis: fields printed only on the first row of a group (a sale date
                      over the sales held that day): an empty cell takes the value above it
  section_field       file apis: a row with a single non-empty cell is a section heading (a
                      report's municipality heading): it is not a record, and its text is put
                      in this field on the rows below it, up to the next heading
  split_note          file apis: {field, pattern, into}: a status printed into a cell ('DOE,
                      JANE-CANCELLED'): the regex's match is cut from field and kept in `into`
  skip_rows           file apis, listing: {field: regex}: rows whose field matches are dropped (a
                      sale line superseded by its reset line further down)
  latest_only         file apis: a field; only the rows with its largest value are kept (a
                      delinquent list that also carries earlier years' lists, long since paid)
  keep_rows           csv: {column: regex}: only rows whose column matches are read (with
                      select, a large file is cut to them while it is parsed)
  regex_fields        file apis: {new field: {field, pattern}}: the pattern's first group in
                      field, or the whole value when it does not match (a case key cut from a
                      reference number that numbers each co-obligor)
  first_filled        file apis: {new field: [fields]}: the first of the fields the row fills
                      (after the date rewrites), e.g. the sale date, else the transfer date
  whole_names         file apis: {new field: {cut, full, more, joins}}: a name column cut at a set
                      width beside one that repeats it whole on some rows only ('ACME HOLDINGS LL',
                      'ACME HOLDINGS LLC'): `full` where it begins with `cut`, else `cut`. With
                      `more`, a column that goes on with the name or holds another owner: added
                      where `full` repeats the name or is empty and 'name | more' matches `joins`
  value_codes         file apis: {new field: {field, codes: {printed value: code}}}: a printed
                      name turned into the code another layer keys by ('Bath Village' ->
                      '462401'); a value not in codes stops the load, so none is missed
  couples             file apis: {field: co_field}: a cell printing a couple as one text, the
                      surname before each ('Doe John F Doe Mary E'), is cut in two at the
                      repeated surname (see split_couple); any other cell stays whole
  map_fields          file apis: {new field: {field, values: {text: value}}}: a value looked up
                      from field's text (a town name to its SWIS code), blank when not listed
  ny_sbl_fields       {new field: field}: a New York print key ('104.00-1-26.5') as
                      the State's 20-digit SBL (see ny_sbl), blank when it is not one;
                      ny_sbl_decimal (feature layers): true when its sublot is a decimal
  text_dates          file apis: fields holding a M/D/YYYY or 'Month D, YYYY' date, turned
                      into ISO dates
  caption_field       a 'Plaintiff vs Defendant' caption, split into the derived fields
                      caption_plaintiff and caption_defendant for use in parties
  enrich              arcgis, listing and file apis: {carto: SQL API url, table, key, field,
                      columns} or {arcgis:
                      another layer's url, key, field, columns}: add columns from that table
                      or layer, looked up by the row's field (e.g. owner by case); zfill: N
                      pads the row's value with leading zeros to N characters first (a list
                      that drops the zeros the other table keeps: '18359' -> '018359').
                      whole_layer: true (arcgis): a lookup of more than ENRICH_LOOKUP_MAX
                      keys reads the layer's key and columns whole once per process
                      instead (order_by: the layer's object id field, default OBJECTID;
                      page_size, default 2000), for a crosswalk used for much of a large
                      layer. unique: true (arcgis,
                      carto): a key whose rows give different column values adds nothing,
                      so an id that names two lots ties none (a crosswalk where the other
                      id is the parcel key). where (arcgis): only the layer's rows matching
                      it are looked up (one county of a statewide layer, whose account
                      numbers repeat from county to county).
                      socrata (also a list of specs): {socrata: portal, dataset, key, field,
                      columns, where (optional: a filter on that dataset, e.g. one county of
                      a state file)}: every row of that dataset whose key is the row's field; each
                      column's distinct values joined with ' | ' (read with split: ' | '),
                      e.g. the additional buyers of a transfer declaration
  date_is_text        arcgis: date_field is ISO text, so windows compare strings, not DATEs
  excel_dates         xlsx: fields holding Excel serial day numbers, turned into ISO dates
  serial_dates        {field: year field}: a field that holds an ISO date on some rows and a
                      spreadsheet day number on others, turned into ISO dates; anything else
                      ('2/23/023') becomes Jan 1 of the row's year field
  us_dates            file apis: fields holding M/D/YYYY dates, turned into ISO dates
  us_short_dates      file apis: fields holding M/D/YY or M.D.YY dates (a two-digit year), into
                      ISO dates: 20YY, or 19YY when 20YY would be more than a year after the
                      fetch (a list of past sales); a M/D/YYYY date in the same field (a list
                      that prints four-digit years on its newer rows) is read as printed
  month_dates         file apis: fields holding a month ('Dec-26', 'December 2026'), turned
                      into the ISO date of its first day
  year_dates          fields holding a year (levy / tax year), read as Jan 1 of that year
  date_years          {new field: a date field}: the 4-digit year of that date, for a uid that
                      holds one debt a year (New York City's lien sale notices)
  number_dates        fields holding a YYYYMMDD number (20211130), turned into ISO dates
  year_end_dates      the same, read as Dec 31 of that year (Utah counties' lists of taxes
                      delinquent at the year's end, published by December 31)
  year_number         socrata: true when date_field is a year held as a number (tax_year
                      2025, with year_dates): the year windows compare numbers
                      (tax_year >= 2025 AND tax_year < 2026), not dates
  tabs                xlsx: a workbook with one tab per county, read as one list: {field (the
                      row's tab name), header_row, only (the tabs to read), titles {field:
                      regex of its column title}, require (fields every tab must have), swap
                      {tab: [a, b]} (two titles printed over each other's column), split
                      {tab: {field, pattern}} (one cell holding several values, by the
                      pattern's named groups), blanks {field: regex} (placeholders read as
                      blank), banner (a regex the text above every tab's titles must match;
                      its named groups, e.g. the tax year, become fields)}
  listed_on           a field name: set to the fetch date on every row (a current list with no
                      per-row date); use it as date_field
  list_date           with listed_on: the list's own as-of date (YYYY-MM-DD) instead of the
                      fetch date, for an annual list whose file carries no date
  url_date            file apis: {field, pattern}: put the date in the file's own address
                      ('...roll-as-of-12-16-2026.xlsm'; the pattern's groups are month, day,
                      year, a two-digit one in the 2000s) in `field` on every row, as ISO text
  one_per             file apis: {by: [fields], latest: field, sum: {name: [fields]}, span:
                      {name: field}, join: {name: field}}: a list with a line per tax unit and
                      year, read as one row per `by` (an account). The row is the line with the
                      highest `latest` value, plus the totals over all its lines ('-paid'
                      subtracts), the first and last value of a field ('2009-2025') and its
                      different values (';' between them)
  single_partition    true: one fetch of the whole (filtered) dataset, no date windows
  past_due_days       N: keep only rows whose date_field is at least N days before the fetch
                      date (a list of open balances that also carries current bills not yet
                      delinquent, e.g. a weekly lender list issued around the due date)
  address_split       {field, prefix, form}: form comma (default) splits
                      "line1, city, ST 12345", slash "line1 / CITY ST 12345", city_state_zip
                      "City, ST 12345", city_st_zip "CITY ST 12345" (no street),
                      street_zip "1 Main St. 40210" (no city or state),
                      street_city "line1, CITY" (no state or zip),
                      street_city_state "line1, City, ST, 12345, USA" or "line1, CITY ST"
                      (a geocoder's comma-separated parts: the zip and a trailing country
                      are optional), into
                      <prefix>line1/city/state/zip (the whole text stays line1 when it does
                      not split that way)
  property_address    {line1: field|[fields], city | city_const, state | state_const, zip,
                      address_row (default true)}: the property the record is about when no
                      parcel id is published and no named party lives there (an eviction's
                      premises, whose tenant is not stored). The text, as printed, goes in
                      the instrument's legal_desc_raw and, unless address_row is false (a
                      block-level address such as '700 Block Of Post Street'), a normalized
                      address row is written for a later address join, as hud_reo does. Its
                      line1 fields are pseudonymized in recorded fixtures
  zip_member          file apis: the download is a zip; read this member (matched on its file
                      name, any case; shell wildcards allowed for a name that carries the
                      issue date, e.g. 'OpenCertificates*.xlsx': the first match in name order) as
                      the file
  report_viewer       xlsx: {steps, format}: the file is a Microsoft ReportViewer report on an
                      ASP.NET page (`url`; Ascent Land Records' Counter Book): the page is read,
                      then each step is a postback of the page's hidden fields plus the step's
                      fields ('{today}' in a value: the fetch date, ISO), the session cookie
                      kept; the report is then exported from the page's ExportUrlBase in
                      `format` (default EXCELOPENXML) and read as the workbook
  report_sections     xlsx: true: a report printed with a title above the header, municipality
                      headings between groups and a totals block after the rows: rows after
                      the first cell reading `Year` beside `Certificates` (the totals) are
                      dropped (with fill_down and skip_rows for the groups themselves: the
                      first fill_down field starts a group, so an owner left blank on a new
                      parcel stays blank)
  positive_amount     file apis: true drops rows whose amount is blank or zero (a list that
                      keeps paid-off parcels at 0.00)
  as_of               file apis: {field, after}: a list with no per-row date. The first date
                      after the text `after` in the title rows above header_row (xlsx, csv) or
                      in the page or document text (html, pdf) is put in `field` on every row
  enabled             false holds the source out of the registry (say why in the config)
  select              optional field list: fetch only these (keeps free text out); xml and
                      xlsx: only these attributes or columns (named as fields:
                      'Date_Conveyed' is date_conveyed) are kept; html and pdf:
                      keep only these of each row (a file printing contact details we don't want)
  date_field          the lien date (docketed / filed); rows without it are skipped
  first_day           rows dated before this day are skipped (a page that keeps old papers)
  partition           year (default) or month windows on date_field, from first_year; or,
                      arcgis only, oid: windows of oid_window (default 2000) object ids
                      (the first order_by field) from the layer's lowest to its highest id,
                      for a layer whose date field is unindexed text, where a date window
                      pages by offset over a full scan (MassGIS took about 50 seconds a
                      page at offset 5,000 on 2026-12-10; an id window about 2)
  uid                 field (or list of fields joined with '-') unique within the dataset
  number              field holding the recording number, kept as instrument_number (default,
                      and when it is blank: the whole uid)
  doc_type            instrument doc_type (JUDGMENT_LIEN, TAX_LIEN_STATE, ...), or
                      {field, map: {VALUE: DOC_TYPE}, default} to map a row's value
  doc_type_raw        constant label, or {field: name or [names]: the first filled}, or
                      {label, flags: [fields]}: the label
                      followed by the names of the flag fields the row marks true
                      ('SF Rent Board eviction notice: nuisance, owner_move_in')
  amount              field holding the amount owed (principal_amount), or a list summed
  latest_by           optional numeric field (a roll's year): of the rows sharing a uid the one
                      with the highest value is read first, so a later roll's correction wins
  zero_amount_is_blank true: an amount of 0.00 is stored as no amount (a case list that
                      prints 0.00 until a judgment is entered)
  amount_in_text      true: the amount is the first dollar figure inside the field's text
                      ('$12,882.00 Guaranty Fund Award' -> 12882.00)
  consideration       deeds and sales: field holding the price paid (instrument consideration)
  book, page          deeds: fields holding the recorded book and page (instrument book, page);
                      book may be a list joined with spaces, blanks skipped (a clerk's
                      initials and the liber number: 'FMC 05685'). A book or page whose last
                      field is only zeros ('00000', a placeholder) is no book: book and page
                      are then both left empty
  book_type           with book: a constant label for the book series (e.g. DEED)
  instrument_number   deeds: field holding the recording number (instrument_number;
                      default the uid; a row with it blank keeps the uid)
  instrument_number_match
                      with instrument_number: regex the whole value must match to be one, for a
                      column that holds a volume on some rows and a recording number on others
                      ('471' | '201703140001432'). A value taken as the number is no book
  facts               {fact: field}: published status facts kept as instrument_fact rows (V0029),
                      one per fact the row fills (the first filled row of the lien in content
                      order); fact is one of VOCABULARIES[instrument_fact.fact]. Numeric facts
                      (FACT_NUMBER) are stored as value_num, date facts (FACT_DATE) as
                      value_date (a value that is not a date writes no row), the rest as
                      value_text, as given.
                      {fact: {field, omit: [values]}} writes no row when the value is one of
                      omit (text compared case-blind, numbers by value): an unchecked box or a
                      0.00 line on a declaration, so no row means the source left it unset
  surplus             a list of money left over from forced sales and held for claimants:
                      {sale_type, holder, winning_bid (optional field), held_on (optional
                      field: the sale date the list prints), paid (optional field: the amount
                      the list says was paid out)}: each row is also a forced_sale (sale_uid =
                      the instrument uid, status held, surplus_amount = the row's amount,
                      surplus_status held, or paid with surplus_amount 0 when the row's amount
                      is blank or zero and its paid amount is above zero; the first lot named);
                      sale_type is one of VOCABULARIES[forced_sale.sale_type], holder of
                      [forced_sale.surplus_holder]
  forced_sale         a list of sales set to be held (a sheriff's sale list): {sale_type, date,
                      status: {field, map: {regex: status}, default}}: each lien is also a
                      forced_sale (sale_uid and foreclosed_uid = the instrument uid, whose
                      amount is the judgment the list prints; the first lot named), dated
                      scheduled_on = the latest `date` its rows print (a reset moves a sale
                      later); status: the first map regex (case-blind) the rows' `field`
                      matches, else default, and unknown when its rows disagree. No case,
                      bid, buyer or surplus is written: the lists loaded print none.
                      sale_type is one of VOCABULARIES[forced_sale.sale_type], or {field,
                      default}: the type a parser wrote in `field`; each status of
                      [forced_sale.status]; not with surplus. status.field may be left out (a
                      list that prints no status: every sale is default); status.unmatched is
                      the status of a printed text no map regex matches (default: default);
                      status.latest: true reads it from the rows of the latest `date` only (a
                      list kept per sale day, where a continued sale has a row for each day).
                      {preset: civilview} fills what is not set from FORCED_SALE_PRESETS: the
                      CivilView sheriff's sale pages (salesweb.civilview.com), date = the
                      config's date_field, status field `status` (a page with no Status column:
                      every sale scheduled) mapped by CIVILVIEW_STATUS, default scheduled (a
                      page of sales set to be held), unmatched unknown
  latest_first        a date field: where rows sharing a uid differ (a sale continued from day
                      to day), the row with the latest date gives the amount and doc type
  min_interval_s      seconds between requests to the host (default 2.0)
  adapter_version     optional: the source's adapter version (default "1"), raised when a
                      change to this module or the config changes the rows the source writes
  tax_sale_events     a tax-sale list: [{stage, date, amount, tax_year, certificate, status,
                      when}]: the tax-sale stages the list prints, as tax_sale_event rows on
                      the lien's parcels (equity.adapters.tax_sale_events)
  released_on         optional field: satisfaction date -> RELEASE + instrument_ref
  closed_on           optional [{field, reason}]: other dates the source prints that close the
                      lien, each with the reason it gives (a NYS tax warrant's vacate and
                      expiration dates): one RELEASE instrument per reason with the earliest
                      such date on or after filing and not after retrieval, its doc_type_raw
                      '<doc_type_raw> <reason>' (the reason kept, not turned into 'satisfied'),
                      its number '<uid>-<REASON>', and a releases instrument_ref
  lapse_date          optional field: the filing's lapse date as the filing office states it
                      (a UCC financing statement's), loaded as maturity_date; a year-9999 date
                      means none (ct.sots.liens). When a filing's rows print different dates
                      (its first entry and a later list of current filings), the latest
                      is the filing's
  amendments          optional {field, originals, uid, original, map, default, roles}: rows
                      whose `field` value is not one of `originals` are filings on an earlier
                      filing (a UCC amendment, continuation, assignment or termination): one
                      instrument per `uid` value (the amendment's own number; instrument uid
                      stable_id(source, 'amendment', number)), doc_type_raw the field's value
                      as printed, doc_type and the instrument_ref type to the filing named in
                      `original` (this source's lien uid) from map {VALUE: [DOC_TYPE,
                      ref_type]} or default. No lapse date or amount. Only parties whose role
                      is in `roles` are read from an amendment row (default [creditor]): a
                      debtor party would make the amendment a debt in a run that counts every
                      instrument of the source; the raw row keeps every name
  also_datasets       socrata, single_partition only: [{dataset, select, order_by, where,
                      rename: {their field: our field}, const: {field: value}}]: more datasets
                      of the same portal read in the same fetch, their rows renamed into this
                      config's fields (fields not renamed are dropped) and added to the
                      dataset's rows (Oregon's current UCC secured-party list beside its
                      monthly filings list). exclude: true reads one for its uids only: a row
                      with a uid it holds is dropped (Norfolk's past sales files, less the
                      sales its current file, a source of its own, still lists)
  satisfied_flag      optional field: a value in satisfied_values (default true/1/yes/y) marks
                      the lien satisfied when no satisfaction date is published.
                      satisfied_needs_no_balance: true marks it only when the amount (a
                      balance due) is blank or 0: a status that can say "terms met" beside
                      a balance still owed. A source listed in config/debt_status.yaml
                      takes its status from there instead (equity.debt_status: every
                      printed word mapped, an unlisted word stops the load), and the
                      record carries that status's mark: " (satisfied)" for paid,
                      " (vacated)", " (released)", " (dismissed)", " (written off)"
  ended_match         optional {field, status: {pattern: status}}: a list that keeps ended
                      cases, told apart only by its free-text note. The first pattern found in
                      the field gives the record that status's mark (statuses as above); a
                      note that matches none leaves the record as it is
  parties           list of {role, name: field|[fields] | const: text, split (optional
                               separator, or a list of them: one field holding several names,
                               e.g. ' | '), strip (optional characters trimmed from each
                               name, e.g. '"' around '"DOE, JANE","ROE, JOHN"'), cut_at
                               (optional text, or a list of them: keep only what comes
                               before it in each name, e.g. ',' for 'DOE LLC, 1 MAIN ST,
                               CANTON OH;'), skip_match (optional regex: a name it finds is
                               no party, e.g. 'ADJUDICATION' for the note 'PARISH
                               ADJUDICATION 2012' among a lot's owners),
                               split_people (optional, true: a cell of people
                               'Jane A Doe, John Doe Jr and Ann Roe' is one party each, an
                               organization stays whole: see split_people),
                               address: {line1: field|[fields], city | city_const, state |
                               state_const, zip} (or csz: one field holding 'CITY ST 12345';
                               or lines: [fields], a mailing address over several fields
                               whose last filled one is the city line, with the street
                               before it), when (optional {field: value}: the party
                               is read only from rows whose field has that value, e.g. a
                               list with one row per party and a party-type column),
                               role_by_type (optional {DOC_TYPE: role}: the party's role on
                               those doc types, `role` on every other: a whole recorder
                               index's first side is the borrower on a deed of trust and
                               the debtor on a lien), comma_list (true: names separated by
                               ',', a comma inside a name written '\\,': 'DOE\\, JANE,ROE\\, JOHN')}
  parcel              {kind: nyc_bbl, borough, block, lot} | {kind: nyc_bbl10, field, strip
                         (optional characters removed first, e.g. '-': '1-01553-0104')}
                      | {kind: pin, field (or a list of fields, one lot each), county_fips
                         (or none: the row's county from county_name_field), strip (optional
                         characters removed from the id, e.g. '-'), zfill (optional width:
                         left-pad with zeros an id published as a number, e.g. 13),
                         split (optional separator: one field naming several lots, e.g.
                         ', '; with a list of fields, each field is split),
                         lstrip_zeros (true: drop leading zeros, as a roll that stores
                         '02-24227' as '224227' does), suffix (optional text appended, e.g.
                         '-000': NC OneMap's parno is the county PIN plus a sub-number),
                         rewrite (optional {pattern, replace}: a regex substitution on the id,
                         e.g. a list that prints '6835-96-8778.000' for the layer's '.00';
                         or a list of them, each applied once, in turn),
                         by_county (optional {5-digit county: {any of these settings}}, over
                         the others for that county's rows, in a statewide list),
                         match (optional regex: after strip and zfill, an id that does not
                         match it whole names no lot, e.g. a field that mixes the roll's
                         property ids with another numbering), evidence (optional fields
                         kept in the link's evidence, e.g. how the county itself matched the
                         document to the lot),
                         prefix (optional {field, map}: map[the row's field] is put before
                         the id, e.g. a report that prints '0011-00000' under the heading
                         'City Of Baraboo' for the layer's '206-0011-00000'; a row whose
                         field is not in the map names no lot)}
  county_fips         jurisdiction when no parcel names a county (5 digits)
  county_name_field   optional field holding the county name (mapped to FIPS in `state`)
  county_aliases      optional {name in the data: county name}, e.g. {DADE: MIAMI-DADE}
  county_from         optional source_id of a parcel layer config (config/states or
                      config/counties): the row's county is read from the same field, the
                      same way (fips3, code_map, ...), as that layer reads it, so a list cut
                      from the layer (its last-sale columns) keys lots exactly as the layer
                      does; the field must be in `select`
  skip_names          name values that are separators, not parties (e.g. AND/OR)
  extra_pii           more fields pseudonymized in recorded fixtures (e.g. an apartment address)
  book_page           [book field, page field] of the recorded document, when the row has them
  files               file apis: {name: url}: several files of one layout (one county's list
                      each), one partition per file; every row gets its file's name as `file`
                      (for county_name_field)
  link_from           file apis and one-page listings: {page, pattern}: the address changes
                      with each issue
                      (a quarter in its name), so it is the first link on `page` whose href
                      matches the regex `pattern`; `url` is the fallback and the base_url.
                      With `all: true` every matching link is a partition {file: key}, the
                      key being the pattern's first group (e.g. the month or fiscal year in
                      the file name): a source published as one file per period.
                      also (with all): [{page, pattern}, ...]: further pages whose matching
                      links are partitions too (weekly files of the current month beside an
                      archive of monthly ones); a key found twice keeps its first link
                      pick: last takes the last matching link instead, pick: latest the
                      link whose key (the pattern's first group, a 'Month YYYY' period such
                      as 'November 2026') is the latest month, for a page that lists one file
                      per month in no date order; then: [{pattern, pick}, ...] follows more
                      hops (a dated folder in a dated folder: each hop's link is the next
                      page). text: a regex the link's words must also match, for a page whose
                      file addresses say nothing ('/DocumentCenter/View/1618')
  search_export       csv: {field, submit: {name: value}, target, values, max_rows}: the list
                      is what the search page's own export button returns. Each of `values`
                      (e.g. every first letter) is a partition {file: value}: `url` is read in
                      a guest session, the search form is posted with the value in `field`,
                      then the export postback `target`. An export of max_rows rows or more
                      was cut off by the site, so it raises instead of loading part of a list
  wide_first          csv: true: the first column's commas are not quoted, so a row with more
                      cells than the header has its extra leading cells joined back
  file_years          file apis: the first year of a source published as one file per year, whose
                      `url` holds '{year}': one partition per year ({file: year}) up to the
                      current one, whose file may not exist yet in January (no rows then)
  gridview            html: the control name of an ASP.NET grid that shows one page of rows at a
                      time: the other pages are asked for as its own page links do (a form
                      post with the page's hidden fields) until a page has no new rows
  append_polls        true: a rolling list (e.g. last month's filings) that drops old rows:
                      refresh.yaml polls it in append mode, each poll a new part, rows already
                      stored dropped (equity.lake.drop_known), so no month is lost
  single_store        true: the same uid can come back in another partition (yearly layers that
                      overlap, a sale listed twice far apart), so every partition is loaded into
                      one store, where it counts once (equity.lake._build_single_store)
  min_interval_s      optional seconds between requests to a host (default 1.0)
  user_agent          optional identifying User-Agent for a host whose firewall refuses the
                      default one (it still names this project; robots.txt is still obeyed)
  min_interval_s      optional: seconds between requests to the host (default 1.0; a longer
                      robots.txt Crawl-delay still wins)
  terms               {url, summary, checked_on, cost_model, robots_checked_on (default
                      checked_on), use_restrictions}
  terms_approved      optional: present and not true (null, with a TODO(Brandon) question
                      in the terms) while the owner has not ruled on a site's terms: the
                      adapter refuses to plan (partitions raise) and health reports it held
                      without a request; fetch and normalize work as usual (fixtures, tests)
  use_restrictions    optional tags (internal_use_only, no_redistribution, ...), top level or
                      under terms, written into the source row's terms summary as
                      RESTRICTED[...], as parcel configs do

A pin made only of zeros ('0000000000', a placeholder some permit systems print when no
parcel was entered) names no lot.
"""

from __future__ import annotations

import csv
import fnmatch
import html
import io
import json
import re
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from functools import cache
from html.parser import HTMLParser
from itertools import pairwise
from pathlib import Path
from typing import Any, ClassVar

import yaml
from python_calamine import CalamineWorkbook

from equity import debt_status
from equity.adapters import (
    eagle_treasurer,
    nj_wipp,
    qpaybill,
    salt_lake_tax,
    tax_sale_events,
    ut_tax_liens,
    va_treasurer,
    wv_sheriff,
)
from equity.adapters.arcgis import ArcGISQuery, get_json
from equity.adapters.arcgis import fetch_all as arcgis_fetch_all
from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.gsa_search import SEARCH as GSA_SEARCH
from equity.adapters.gsa_search import export_csv, session_client
from equity.adapters.http import USER_AGENT, PoliteClient, Response
from equity.adapters.itax import export_delinquent
from equity.adapters.lien_no_parcel import amendment_refs
from equity.adapters.nd_cpt_tax import delinquent, parcel_numbers
from equity.adapters.nebraska_deeds_online import hidden_fields
from equity.adapters.pdf_centered import centered_rows
from equity.adapters.pdf_lists import TOLERANCE, pdf_lines, pdf_rows
from equity.adapters.pdf_table import Text, page_texts, pdf_engine, pdf_table, pdf_text
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.sale_listings import PARSERS, json_rows, latest_rows, select_dates
from equity.adapters.socrata import SocrataQuery, fetch_all
from equity.adapters.state_parcels import (
    county_from_spec,
    norm_parcel_id,
    normalized_address,
    parcel_config,
)
from equity.adapters.taxsifter import export_sales
from equity.adapters.tn_trustee import export_unpaid
from equity.adapters.tyler_selfservice import SessionTransport
from equity.config import CONFIG_DIR
from equity.geo import counties, norm_county_name
from equity.matching.orgs import classify, clean
from equity.schema.enums import DOC_TYPES, REF_TYPES, VOCABULARIES
from equity.schema.ids import stable_id

LIENS_DIR = CONFIG_DIR / "liens"
REQUIRED = ("source_id", "state", "date_field", "uid", "doc_type", "doc_type_raw", "parties",
            "terms")  # fmt: skip
API_KEYS = {"socrata": ("portal", "dataset"), "ckan": ("portal", "resource_id"),
            "arcgis": ("layer_url",), "xlsx": ("url",), "csv": ("url",),
            "html": ("url",), "pdf": ("url", "header"), "carto": ("carto", "table"),
            "listing": ("url", "parser"), "gsa_export": ("url", "export"),
            "taxsifter": ("url", "first_day"), "itax": ("url", "slices"),
            "eagle_treasurer": ("url", "slices", "prefixes"),
            "tn_trustee": ("url", "entity"), "qpaybill": ("url",),
            "wv_sheriff": ("url", "districts"), "va_treasurer": ("url", "accounts"),
            "nj_wipp": ("url", "town", "starts", "collector"),
            "salt_lake_tax": ("url",), "ut_tax_liens": ("url",),
            "xml": ("url", "xml_row"),
            "nd_cpt": ("url", "cid", "slices")}  # fmt: skip
FILE_APIS = ("xlsx", "csv", "html", "pdf", "xml")
# tn_trustee reads map numbers ending in a letter in these groups: all at once outlasts a run.
TN_LETTERS = ("ABCD", "EFGH", "IJKL", "MNOP", "QRSTUV", "WXYZ")
SEARCH_APIS = (
    "gsa_export",
    "taxsifter",
    "itax",
    "eagle_treasurer",
    "tn_trustee",
    "qpaybill",
    "wv_sheriff",
    "va_treasurer",
    "nj_wipp",
    "salt_lake_tax",
    "ut_tax_liens",
)  # a search read whole, session by session
ACCESS = {"arcgis": "arcgis", "xlsx": "bulk", "csv": "bulk", "html": "html", "pdf": "bulk",
          "listing": "html", "gsa_export": "html", "taxsifter": "html",
          "itax": "html", "eagle_treasurer": "html", "tn_trustee": "html", "qpaybill": "html",
          "wv_sheriff": "html", "va_treasurer": "html", "nj_wipp": "html",
          "salt_lake_tax": "html", "ut_tax_liens": "bulk", "xml": "bulk",
          "nd_cpt": "html"}  # fmt: skip
MONTHS = {m: i for i, m in enumerate(("january", "february", "march", "april", "may", "june",
          "july", "august", "september", "october", "november", "december"), start=1)}  # fmt: skip
US_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
# 'Sep 30, 2021' and 'Sept. 30, 2021' as well as 'September 30, 2021'
MONTH_ABBR = {**{m[:3]: i for m, i in MONTHS.items()}, "sept": 9}
MONTH_NUMBER = {**MONTHS, **MONTH_ABBR}
# a comma with or without a space after it ('May 14,2021', as Worcester County MD prints it);
# a day range gives its last day ('SEPTEMBER 10-11, 2026', a two-day sale as Fresno County CA
# titles its list)
LONG_DATE = re.compile(r"\b(" + "|".join(MONTH_NUMBER)
                       + r")\.?\s+(?:\d{1,2}\s*-\s*)?(\d{1,2})(?:,\s*|\s+)(\d{4})\b",
                       re.IGNORECASE)  # fmt: skip
# '15th of April, 2026' or '22 December 2026', read only where neither form above is found
DAY_FIRST = re.compile(r"\b(\d{1,2})\s*(?:st|nd|rd|th)?\s*(?:(?:day\s+)?of\s+|\s)("
                       + "|".join(MONTHS) + r"),?\s*(\d{4})(?!\d)", re.IGNORECASE)  # fmt: skip
SATISFIED = ("true", "1", "yes", "y")
XLSX_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
EXCEL_EPOCH = date(1899, 12, 30)
# NYC borough name or digit -> (county FIPS, NYS SWIS prefix), as in the ACRIS config.
BOROUGHS = {
    "1": ("36061", "620100"), "MANHATTAN": ("36061", "620100"),
    "2": ("36005", "600100"), "BRONX": ("36005", "600100"),
    "3": ("36047", "610100"), "BROOKLYN": ("36047", "610100"),
    "4": ("36081", "630100"), "QUEENS": ("36081", "630100"),
    "5": ("36085", "640100"), "STATEN ISLAND": ("36085", "640100"),
}  # fmt: skip
BOROUGH_DIGIT = {"MANHATTAN": "1", "BRONX": "2", "BROOKLYN": "3", "QUEENS": "4",
                 "STATEN ISLAND": "5"}  # fmt: skip


# An amendment whose filing type the config does not map: a change to the filing it names.
AMENDMENT_DEFAULT = ("MODIFICATION", "modifies")


class LienConfigError(ValueError):
    pass


@dataclass(frozen=True)
class LienConfig:
    data: Mapping[str, Any]

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    @property
    def pii_fields(self) -> tuple[str, ...]:
        out: set[str] = set()
        for p in self.data["parties"]:
            if p.get("person_names", True):
                out |= set(_fields(p.get("name")))
            out |= set(_fields((p.get("address") or {}).get("line1")))
            out |= set(_fields((p.get("address") or {}).get("lines")))
        out |= set(_fields((self.data.get("property_address") or {}).get("line1")))
        return tuple(sorted(out | set(self.data.get("extra_pii") or ())))


def _fields(spec: Any) -> list[str]:
    if spec is None or isinstance(spec, dict):
        return []
    return [spec] if isinstance(spec, str) else [str(s) for s in spec]


# The CivilView sheriff's sale pages' printed status words (the Status or Property Status
# column, where a county shows one), first match wins, case-blind. A word the vocabulary has no
# status for (a bankruptcy hold, Louisiana 'Stopped') is unknown, never guessed.
CIVILVIEW_STATUS: dict[str, str] = {
    r"BANKRUP|\bHOLD\b|\bSTAY|STOPPED": "unknown",
    r"PURCHASED|\bSOLD\b": "held",
    r"REDEEM": "redeemed",
    r"CANCELL?ED": "cancelled",
    r"ADJOURN|POSTPONE|RESCHEDULE": "postponed",
    r"^SCHEDULED\b": "scheduled",
}
# forced_sale presets: {preset: name} fills the keys a config does not set. CivilView sales
# are sales by the sheriff (Guadalupe TX: a constable) under a court's judgment of foreclosure
# or decree, as each page says; no page says which lien each forecloses, so sale_type is other
# (as Grant County IN).
FORCED_SALE_PRESETS: dict[str, dict[str, Any]] = {
    "civilview": {
        "sale_type": "other",
        "status": {
            "field": "status",
            "map": CIVILVIEW_STATUS,
            "default": "scheduled",
            "unmatched": "unknown",
        },
    },
}


def _expand_forced_sale(data: dict[str, Any]) -> None:
    """Config forced_sale {preset: name, ...}: the preset's keys under the config's own (the
    status mapping merged key by key); date defaults to the config's date_field."""
    spec = data.get("forced_sale")
    if not isinstance(spec, dict) or "preset" not in spec:
        return
    preset = FORCED_SALE_PRESETS.get(str(spec["preset"]))
    if preset is None:
        raise LienConfigError(f"forced_sale preset {spec['preset']!r} is not one of "
                              f"{sorted(FORCED_SALE_PRESETS)}")  # fmt: skip
    own = {k: v for k, v in spec.items() if k != "preset"}
    status = {**preset["status"], **(own.pop("status", None) or {})}
    data["forced_sale"] = {"date": data.get("date_field"), **preset, **own, "status": status}


def _check_forced_sale(path: Path, spec: Any, surplus: bool) -> None:
    """Config forced_sale: a known sale_type, a date field, known statuses, no surplus."""
    if spec is None:
        return
    statuses = VOCABULARIES[("forced_sale", "status")]
    status = spec.get("status") if isinstance(spec, dict) else None
    kind = spec.get("sale_type") if isinstance(spec, dict) else None
    if isinstance(kind, dict):
        kind = kind.get("default") if kind.get("field") else None
    if (
        surplus
        or not isinstance(spec, dict)
        or kind not in VOCABULARIES[("forced_sale", "sale_type")]
        or not spec.get("date")
        or not isinstance(status, dict)
        or (status.get("map") and not status.get("field"))
        or status.get("default") not in statuses
        or status.get("unmatched", status.get("default")) not in statuses
        or not all(v in statuses for v in (status.get("map") or {}).values())
    ):
        raise LienConfigError(f"{path.name}: forced_sale needs a known sale_type, a date, a "
                              "status field (where it maps) with known statuses and a "
                              "default, and no surplus")  # fmt: skip
    for pattern in status.get("map") or {}:
        try:
            re.compile(str(pattern))
        except re.error as e:
            raise LienConfigError(f"{path.name}: forced_sale status {pattern!r}: {e}") from e


def load_lien_config(path: Path) -> LienConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    api = data.get("api", "socrata")
    if api not in API_KEYS:
        raise LienConfigError(f"{path.name}: unknown api {api!r}")
    need = [*REQUIRED, *API_KEYS[api]]
    if api == "arcgis":  # layer_url (date windows) or layer_urls (one partition per layer)
        need = [k for k in need if k != "layer_url"]
        if "layer_url" not in data and "layer_urls" not in data:
            raise LienConfigError(f"{path.name}: missing ['layer_url' or 'layer_urls']")
    missing = [k for k in need if k not in data]
    if missing:
        raise LienConfigError(f"{path.name}: missing {missing}")
    for spec in data.get("closed_on") or []:
        if not (isinstance(spec, dict) and spec.get("field")
                and re.fullmatch(r"[a-z_]+", str(spec.get("reason") or ""))):  # fmt: skip
            raise LienConfigError(f"{path.name}: closed_on needs a field and a lower-case reason")
    if data.get("partition", "year") not in ("year", "month", "none", "oid"):
        raise LienConfigError(f"{path.name}: partition must be year, month, none or oid")
    if data.get("partition") == "oid" and (api != "arcgis" or "layer_url" not in data):
        raise LienConfigError(f"{path.name}: partition oid needs api arcgis and layer_url")
    for name, keys in (("options", {"select", "url", "into", "since"}),
                       ("latest_listing", {"key", "date", "first"})):  # fmt: skip
        if name in data and (api != "listing" or set(data[name] or {}) != keys):
            raise LienConfigError(f"{path.name}: {name} needs api listing and {sorted(keys)}")
    if api == "gsa_export" and (
        data["export"] not in GSA_SEARCH or ("date_fields" in data) != ("first_day" in data)
    ):
        raise LienConfigError(f"{path.name}: gsa_export needs export t or s, and "
                              "date_fields and first_day together")  # fmt: skip
    kind = (data.get("parcel") or {}).get("kind")
    if kind not in (None, "nyc_bbl", "nyc_bbl10", "pin"):
        raise LienConfigError(f"{path.name}: unknown parcel kind {kind!r}")
    pin_match = (data.get("parcel") or {}).get("match")
    if pin_match is not None:
        try:
            re.compile(str(pin_match))
        except re.error as e:
            raise LienConfigError(f"{path.name}: parcel match is not a regex: {e}") from e
    number_match = data.get("instrument_number_match")
    if number_match is not None:
        if not data.get("instrument_number"):
            raise LienConfigError(f"{path.name}: instrument_number_match needs instrument_number")
        try:
            re.compile(str(number_match))
        except re.error as e:
            raise LienConfigError(f"{path.name}: instrument_number_match: {e}") from e
    enrich = data.get("enrich")
    for one in enrich if isinstance(enrich, list) else [enrich] if enrich else []:
        flags = {k: one[k] for k in ("unique", "whole_layer") if k in one}
        if any(not isinstance(v, bool) for v in flags.values()):
            raise LienConfigError(f"{path.name}: enrich unique and whole_layer are true/false")
        if flags.get("whole_layer") and not one.get("arcgis"):
            raise LienConfigError(f"{path.name}: enrich whole_layer and where need an arcgis layer")
        if "where" in one and not (one.get("arcgis") or one.get("socrata")):
            raise LienConfigError(f"{path.name}: enrich where: need an arcgis or socrata table")
    if not data.get("parcel") and not data.get("county_fips"):
        raise LienConfigError(f"{path.name}: needs parcel or county_fips")
    prefix = (data.get("parcel") or {}).get("prefix")
    if prefix is not None and not (isinstance(prefix, dict) and prefix.get("field")
                                   and isinstance(prefix.get("map"), dict)):  # fmt: skip
        raise LienConfigError(f"{path.name}: parcel prefix needs a field and a map")
    if data.get("source_id") in debt_status.sources():
        if data.get("satisfied_flag"):
            raise LienConfigError(f"{path.name}: its status is read from config/debt_status.yaml:"
                                  " drop satisfied_flag")  # fmt: skip
        status_fields = {f["field"] for f in
                         debt_status.load()["sources"][data["source_id"]]["fields"]}  # fmt: skip
        missing = sorted(status_fields - set(data["select"])) if data.get("select") else []
        if missing:
            raise LienConfigError(f"{path.name}: debt_status.yaml reads {missing}, not selected")
    unknown = set(data.get("facts") or {}) - set(VOCABULARIES[("instrument_fact", "fact")])
    if unknown:
        raise LienConfigError(f"{path.name}: unknown facts {sorted(unknown)}")
    for fact, spec in (data.get("facts") or {}).items():
        if isinstance(spec, dict) and (not spec.get("field") or set(spec) - {"field", "omit"}):
            raise LienConfigError(f"{path.name}: fact {fact} needs a field (and only omit)")
    surplus = data.get("surplus")
    if surplus is not None and (
        surplus.get("sale_type") not in VOCABULARIES[("forced_sale", "sale_type")]
        or surplus.get("holder") not in VOCABULARIES[("forced_sale", "surplus_holder")]
        or set(surplus) - {"sale_type", "holder", "winning_bid", "held_on", "paid"}
    ):
        raise LienConfigError(f"{path.name}: surplus needs a known sale_type and holder "
                              "(and only winning_bid, held_on, paid)")  # fmt: skip
    try:
        _expand_forced_sale(data)
    except LienConfigError as e:
        raise LienConfigError(f"{path.name}: {e}") from e
    _check_forced_sale(path, data.get("forced_sale"), surplus is not None)
    date_years = data.get("date_years") or {}
    if not isinstance(date_years, dict) or any(not f or f == n for n, f in date_years.items()):
        raise LienConfigError(f"{path.name}: date_years needs a new field for each date field")
    if "tax_sale_events" in data:
        try:
            tax_sale_events.check(data["tax_sale_events"], data.get("year_dates") or (),
                                  data.get("listed_on"))  # fmt: skip
        except ValueError as e:
            raise LienConfigError(f"{path.name}: {e}") from e
    _check_amendments(path, data.get("amendments"))
    also = data.get("also_datasets")
    if also is not None and (
        api != "socrata"
        or not data.get("single_partition")
        or not isinstance(also, list)
        or not all(isinstance(a, dict) and a.get("dataset") and a.get("rename") for a in also)
    ):
        raise LienConfigError(f"{path.name}: also_datasets needs api socrata, single_partition "
                              "and a dataset and rename on each")  # fmt: skip
    return LienConfig(data)


def _check_amendments(path: Path, spec: Any) -> None:
    if spec is None:
        return
    need = ("field", "originals", "uid", "original")
    if not isinstance(spec, dict) or any(not spec.get(k) for k in need):
        raise LienConfigError(f"{path.name}: amendments needs {list(need)}")
    pairs = [*(spec.get("map") or {}).values(), spec.get("default") or AMENDMENT_DEFAULT]
    for pair in pairs:
        ok = (isinstance(pair, list | tuple) and len(pair) == 2 and pair[0] in DOC_TYPES
              and pair[1] in REF_TYPES)  # fmt: skip
        if not ok:
            raise LienConfigError(f"{path.name}: amendments map {pair!r}: [doc_type, ref_type]")
    if not isinstance(spec.get("roles") or [], list):
        raise LienConfigError(f"{path.name}: amendments roles must be a list")


# instrument_fact.value_num: dollars, a sale's parcel count, a permit's square feet and units
FACT_NUMBER = frozenset({"penalty_imposed", "paid_amount", "outstanding_mortgage",
                         "parcels_in_sale", "square_feet", "dwelling_units", "units_added",
                         "units_removed", "lots_proposed", "units_proposed",
                         "sale_mortgage", "down_payment"})  # fmt: skip
FACT_DATE = frozenset({"case_status_on", "case_approved_on", "hearing_on"})


def _text(value: Any) -> str | None:
    if value is None:
        return None
    s = " ".join(str(value).split())
    return s or None


def rename_row(row: Mapping[str, Any], spec: Mapping[str, Any]) -> dict[str, Any]:
    """An also_datasets row in the config's fields: `rename` {theirs: ours} (other fields
    dropped), then `const` {field: value}."""
    out = {str(ours): row[theirs] for theirs, ours in (spec.get("rename") or {}).items()
           if theirs in row}  # fmt: skip
    return {**out, **{str(k): v for k, v in (spec.get("const") or {}).items()}}


def _party_applies(party: Mapping[str, Any], row: Mapping[str, Any]) -> bool:
    """A party spec's `when` {field: value}: every field must hold that value (case and
    surrounding blanks ignored); a spec with no `when` reads every row."""
    when = party.get("when") or {}
    return all(
        str(row.get(f) or "").strip().upper() == str(v).strip().upper() for f, v in when.items()
    )


def _join(row: Mapping[str, Any], spec: Any) -> str | None:
    parts = [_text(row.get(f)) for f in _fields(spec)]
    return " ".join(p for p in parts if p) or None


def _join_lines(row: Mapping[str, Any], spec: Any) -> str | None:
    """_join with the cells' line breaks kept, for a name printed above its mailing address."""
    cells = [str(row.get(f) or "").splitlines() for f in _fields(spec)]
    texts = ["\n".join(x for x in map(_text, lines) if x) for lines in cells]
    return " ".join(x for x in texts if x) or None


def _book_page(row: Mapping[str, Any], book: Any, page: Any) -> tuple[str | None, str | None]:
    """(book, page) from the config's book field (or fields, space-joined) and page field. A
    zeros placeholder ('00000') in the book's last field or in the page names no record."""

    def placeholder(value: str | None) -> bool:
        return value is not None and not value.strip("0")

    names = _fields(book)
    if not names or placeholder(_text(row.get(names[-1]))):
        return None, None
    text = _join(row, names)
    page_text = _text(row.get(page)) if page and text else None
    return text, (None if placeholder(page_text) else page_text)


def _date(value: Any) -> date | None:
    """ISO date text (also YYYY.MM.DD), ArcGIS epoch milliseconds, or a bare year (-> Jan 1)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        v = int(value)
        if 1800 <= v <= 2200:
            return date(v, 1, 1)
        # Epoch milliseconds, negative before 1970 (deeds back to 1880). Under a day of them is no
        # date: a YYYYMMDD number, an Excel serial day or a 0 that stands for none. Within four
        # months of 1970 a number could be epoch seconds, so only a whole hour, as a day's
        # midnight is, counts there.
        if abs(v) >= 10**10 or (abs(v) >= 86_400_000 and v % 3_600_000 == 0):
            try:
                return (datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=v)).date()
            except (OverflowError, OSError, ValueError):
                return None
        return None
    if not isinstance(value, str):
        return None
    s = value.strip()
    if len(s) == 4 and s.isdigit() and 1800 <= int(s) <= 2200:
        return date(int(s), 1, 1)
    if len(s) < 10:
        return None
    if re.fullmatch(r"[0-9]{4}\.[0-9]{2}\.[0-9]{2}", s[:10]):  # YYYY.MM.DD (MD SDAT)
        s = s[:10].replace(".", "-")
    if re.fullmatch(r"[0-9]{2}[-/][0-9]{2}[-/][0-9]{4}", s[:10]):  # MM-DD-YYYY, MM/DD/YYYY
        try:
            return date(int(s[6:10]), int(s[:2]), int(s[3:5]))
        except ValueError:
            return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def _amount(value: Any) -> Decimal | None:
    try:
        d = Decimal(str(value).replace(",", "").replace("$", ""))
    except (InvalidOperation, ValueError):
        return None
    return d if d >= 0 else None


ENRICH_LOOKUP_MAX = 2_000  # Socrata enrich: more keys than this read the whole table once
# Socrata enrich tables read whole, by (portal, dataset): {key: [rows]} for this process.
_SOCRATA_TABLES: dict[tuple[str, str, str], dict[str, list[dict[str, Any]]]] = {}
# ArcGIS enrich layers read whole, by (layer, key, columns...): {key: [columns]}, sorted.
_ARCGIS_TABLES: dict[tuple[str, ...], dict[str, list[dict[str, Any]]]] = {}
DOLLARS = re.compile(r"\$\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)")


def _amount_in_text(value: Any) -> Decimal | None:
    """The first dollar figure in a text ('$7,779 Guaranty Fund Award' -> 7779); None if none."""
    m = DOLLARS.search(str(value or ""))
    return _amount(m.group(1)) if m else None


@cache
def _county_by_name(state: str) -> dict[str, str]:
    return {norm_county_name(c.name): c.fips5 for c in counties() if c.state == state}


def nyc_bbl(borough: Any, block: Any, lot: Any) -> str | None:
    b = BOROUGH_DIGIT.get(str(borough or "").strip().upper(), str(borough or "").strip())
    try:
        blk, lt = int(str(block)), int(str(lot))
    except ValueError:
        return None
    if b not in "12345" or len(b) != 1 or not (0 < blk <= 99999 and 0 < lt <= 9999):
        return None
    return f"{b}{blk:05d}{lt:04d}"


def _header(text: str) -> str:
    """A spreadsheet column title as a config field name: 'Date Posted on the WALL' ->
    'date_posted_on_the_wall'."""
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _xml(part: bytes) -> ET.Element:
    """Parse one workbook part. Workbooks never declare a DTD, so one that does is refused
    (no entity expansion from a downloaded file)."""
    if b"<!DOCTYPE" in part or b"<!ENTITY" in part:
        raise LienConfigError("workbook part declares a DTD; refused")
    return ET.fromstring(part)  # noqa: S314 - DTDs refused above; repo-configured gov host


def _cell_text(value: Any) -> str:
    """A workbook cell as text: whole numbers without '.0', other numbers in their shortest
    form, date cells as ISO dates (with the time only when it is not midnight), booleans as
    1/0 (as the file stores them)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time() else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


EXPORT_URL = re.compile(r'"ExportUrlBase":"([^"]+)"')


def xlsx_table(content: bytes, sheet: int = 0) -> list[list[str]]:
    """One worksheet (0-based, in the workbook's own tab order) as a list of rows of cell
    text, read with python-calamine: .xlsx, .xlsm, .xlsb, .xls and .ods. Date-formatted cells
    come out as ISO dates (excel_dates passes those through unchanged); rows that are empty
    in every cell are dropped, as rows absent from the file always were. A negative sheet
    counts from the last tab (-1: the last), for a workbook that adds a tab each month."""
    book = CalamineWorkbook.from_filelike(io.BytesIO(content))
    if sheet < 0:
        sheet += len(book.sheet_names)
    rows = book.get_sheet_by_index(sheet).to_python(skip_empty_area=False)
    table = [[_cell_text(v) for v in row] for row in rows]
    return [r for r in table if any(c != "" for c in r)]


def xlsx_tabs(content: bytes, spec: Mapping[str, Any]) -> list[list[str]]:
    """The tabs `spec` names (config `tabs`), one per county, as one table: a header of the
    tab name, the banner above the titles and the spec's fields, then every row that has a
    value. A tab named in `only` but absent, or one with no bill or name column, raises: a
    changed workbook must not load as an empty or shifted list."""
    book = CalamineWorkbook.from_filelike(io.BytesIO(content))
    tabs = {name.strip(): i for i, name in enumerate(book.sheet_names)}
    titles = {str(f): re.compile(str(p), re.I) for f, p in spec["titles"].items()}
    splits = spec.get("split") or {}
    extra = [g for one in splits.values() for g in re.compile(str(one["pattern"])).groupindex]
    fields = list(dict.fromkeys([*titles, *extra]))
    blanks = {str(f): re.compile(str(p), re.I) for f, p in (spec.get("blanks") or {}).items()}
    head = int(spec["header_row"])
    above = re.compile(str(spec.get("banner", "")))
    out = [[str(spec["field"]), "banner", *above.groupindex, *fields]]
    for tab in map(str, spec["only"]):
        if tab not in tabs:
            raise LienConfigError(f"the workbook has no tab {tab!r}")
        sheet = book.get_sheet_by_index(tabs[tab]).to_python(skip_empty_area=False)
        rows = [[_cell_text(v).strip() for v in row] for row in sheet]
        banner = " ".join(c for r in rows[:head] for c in r if c)
        found = above.search(banner)
        if found is None:
            raise LienConfigError(f"tab {tab!r}: its title does not match the config's banner")
        at: dict[str, int] = {}
        for i, title in enumerate(rows[head] if len(rows) > head else []):
            name = next((f for f, rx in titles.items() if rx.search(title)), None)
            if name is not None:
                at.setdefault(name, i)
        missing = [f for f in spec["require"] if f not in at]
        if missing:
            raise LienConfigError(f"tab {tab!r} has no column for {', '.join(missing)}")
        swap = (spec.get("swap") or {}).get(tab)
        if swap:  # two titles printed over each other's column
            at[swap[0]], at[swap[1]] = at[swap[1]], at[swap[0]]
        for row in rows[head + 1 :]:
            got = {f: row[i] for f, i in at.items()}
            if not any(got.values()):
                continue
            one = splits.get(tab)
            m = re.fullmatch(str(one["pattern"]), got.get(one["field"], "")) if one else None
            if m:
                got.update({k: (v or "").strip() for k, v in m.groupdict().items()})
            for f, rx in blanks.items():
                if rx.fullmatch(got.get(f, "")):
                    got[f] = ""
            out.append([tab, banner, *found.groups(""), *(got.get(f, "") for f in fields)])
    return out


def xlsx_rows(content: bytes, sheet: int = 0, header_row: int = 0) -> list[dict[str, str]]:
    """Rows of one worksheet as {column field name: cell text}; row header_row (0-based) is
    the header and rows above it (a title banner) are dropped."""
    return table_rows(xlsx_table(content, sheet)[header_row:])


def one_per(rows: list[dict[str, Any]], spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The lines of a list added up into one row per `by` value, in first-line order (the
    one_per option). A cell to be added that is not a number raises: no line is left out."""
    groups: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(tuple(str(r.get(f) or "") for f in spec["by"]), []).append(r)
    out = []
    for lines in groups.values():
        latest: dict[str, Any] = max(lines, key=lambda r: str(r.get(spec["latest"]) or ""))
        row = dict(latest)
        for name, fields in (spec.get("sum") or {}).items():
            total = Decimal(0)
            for r in lines:
                for f in fields:
                    text = str(r.get(f.lstrip("-")) or "0")
                    value = Decimal(text.replace(",", "").replace("$", ""))
                    total += -value if f.startswith("-") else value
            row[name] = str(total.quantize(Decimal("0.01")))
        for name, f in (spec.get("span") or {}).items():
            seen = sorted({str(r[f]) for r in lines if r.get(f)})
            row[name] = "-".join(dict.fromkeys((seen[0], seen[-1]))) if seen else ""
        for name, f in (spec.get("join") or {}).items():
            row[name] = "; ".join(sorted({str(r[f]) for r in lines if r.get(f)}))
        out.append(row)
    return out


def url_date(url: str, pattern: str) -> str | None:
    """The date in a file's address, by the pattern's month, day and year groups."""
    m = re.search(pattern, url)
    if m is None:
        return None
    month, day, year = (int(g) for g in m.groups())
    return date(year + 2000 if year < 100 else year, month, day).isoformat()


def table_rows(table: list[list[str]]) -> list[dict[str, str]]:
    """A header row and data rows as {column field name: cell text}; blank rows dropped."""
    if not table:
        return []
    head = [_header(h) for h in table[0]]
    out = []
    for r in table[1:]:
        rec = {h: (r[i].strip() if i < len(r) else "") for i, h in enumerate(head) if h}
        if any(rec.values()):
            out.append(rec)
    return out


def xml_table(content: bytes, row_tag: str, keep: Iterable[str] | None = None) -> list[list[str]]:
    """The elements named row_tag in an XML file as a header row (attribute names, in order
    of first appearance) and data rows (attribute values, '' where a row lacks one). With keep
    (field names, as _header writes them) only those attributes are read. Read as a stream:
    each row element is dropped once read. A file that declares a DTD is refused, so no
    entity is ever expanded from a downloaded file."""
    if b"<!DOCTYPE" in content or b"<!ENTITY" in content:
        raise LienConfigError("XML file declares a DTD; refused")
    wanted = {str(k) for k in keep} if keep else None
    header: dict[str, None] = {}
    records: list[dict[str, str]] = []
    root: ET.Element | None = None
    # DTDs refused above; the file comes from a repo-configured county host.
    for event, el in ET.iterparse(io.BytesIO(content), events=("start", "end")):  # noqa: S314
        if root is None:
            root = el
        if event != "end" or el.tag != row_tag:
            continue
        rec = {k: v for k, v in el.attrib.items() if wanted is None or _header(k) in wanted}
        header.update(dict.fromkeys(rec))
        records.append(rec)
        root.clear()  # the rows read so far are no longer held by the tree
    names = list(header)
    return [names, *([r.get(h, "") for h in names] for r in records)] if records else []


HIDDEN = re.compile(r'<input type="hidden" name="([^"]+)"[^>]*?value="([^"]*)"')


def join_wide_first(table: list[list[str]], delimiter: str = ",") -> list[list[str]]:
    """wide_first: the header without its blank trailing cells, and each row's extra leading
    cells joined into the first column."""
    header = list(table[0]) if table else []
    while header and not header[-1].strip():
        header.pop()
    n = len(header)
    out = [header]
    for row in table[1:]:
        cells = list(row)
        while len(cells) > n and not cells[-1].strip():
            cells.pop()
        extra = len(cells) - n
        out.append(
            [delimiter.join(cells[: extra + 1]), *cells[extra + 1 :]] if extra > 0 else cells
        )
    return out


def csv_table(
    content: bytes,
    delimiter: str = ",",
    select: Sequence[str] = (),
    keep: Mapping[str, str] | None = None,
) -> list[list[str]]:
    """A delimited text file as rows of cell text (a UTF-8 byte-order mark is dropped). With
    `select` or `keep` (config keep_rows) the first row is the header, and only the selected
    columns of the rows whose fields match every regex are held in memory."""
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    if not select and not keep:
        return [list(r) for r in reader]
    header = [h.strip() for h in next(reader, [])]
    cols = [str(c) for c in select] or header
    missing = sorted({*cols, *(keep or {})} - set(header))
    if missing:
        raise LienConfigError(f"columns missing from the file: {missing}")
    at = [header.index(c) for c in cols]
    tests = [(header.index(f), re.compile(rx)) for f, rx in (keep or {}).items()]
    out = [cols]
    for r in reader:
        if len(r) == len(header) and all(rx.search(r[i]) for i, rx in tests):
            out.append([r[i] for i in at])
    return out


class _TableParser(HTMLParser):
    """Every <table> on a page as rows of cell text (th and td), plus the page's text. A cell
    with rowspan=N is repeated in its column on the N - 1 rows below it (a list that prints a
    taxpayer's rank and total once over that taxpayer's warrants). A row left open (no </tr>)
    ends where the table's next row starts, as in a browser."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []
        self.text: list[str] = []
        self._row: list[tuple[str, int]] | None = None
        self._row_table = 0  # how many tables had started when the open row did
        self._cell: list[str] | None = None
        self._span = 1
        self._down: dict[int, tuple[int, str]] = {}  # column -> (rows still to fill, text)
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "table":
            self.tables.append([])
            self._down = {}
        elif tag == "tr" and self.tables:
            if self._row and self._row_table == len(self.tables):
                self.tables[-1].append(self._place(self._row))
            self._row, self._row_table = [], len(self.tables)
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
            span = dict(attrs).get("rowspan") or "1"
            self._span = min(int(span), 1000) if span.strip().isdigit() else 1
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append((" ".join("".join(self._cell).split()), self._span))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.tables[-1].append(self._place(self._row))
            self._row = None

    def _place(self, cells: list[tuple[str, int]]) -> list[str]:
        """The row's cells with the cells spanning down from rows above put in their columns."""
        row: list[str] = []
        todo = list(cells)
        while todo or any(c >= len(row) for c in self._down):
            col = len(row)
            if col in self._down:
                left, text = self._down[col]
                row.append(text)
                if left > 1:
                    self._down[col] = (left - 1, text)
                else:
                    del self._down[col]
            elif todo:
                text, span = todo.pop(0)
                row.append(text)
                if span > 1:
                    self._down[col] = (span - 1, text)
            else:
                row.append("")
        return row

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        self.text.append(data)
        if self._cell is not None:
            self._cell.append(data)


class _BlockParser(HTMLParser):
    """Every <p> (or other `block_tag`) of a page as its <br>-separated lines of text."""

    def __init__(self, block_tag: str = "p") -> None:
        super().__init__(convert_charrefs=True)
        self.block_tag = block_tag
        self.blocks: list[list[str]] = []
        self._lines: list[list[str]] | None = None
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == self.block_tag:
            self._end()
            self._lines = [[]]
        elif tag == "br" and self._lines is not None:
            self._lines.append([])

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag == self.block_tag:
            self._end()

    def handle_data(self, data: str) -> None:
        if not self._skip and self._lines is not None:
            self._lines[-1].append(data)

    def _end(self) -> None:
        if self._lines is not None:
            lines = [" ".join("".join(ln).split()) for ln in self._lines]
            self.blocks.append([ln for ln in lines if ln])
        self._lines = None


def html_blocks(content: bytes, names: list[str],
                require: Mapping[str, str] | None = None,
                tag: str = "p") -> list[list[str]]:  # fmt: skip
    """A header row (`names`) and one row per <p> (or `tag`) holding exactly len(names) non-blank
    <br>-separated lines whose `require` columns match their regexes."""
    p = _BlockParser(tag)
    p.feed(content.decode("utf-8", errors="replace"))
    p.close()
    p._end()
    want = {names.index(k): re.compile(v) for k, v in (require or {}).items()}
    rows = [b for b in p.blocks if len(b) == len(names)
            and all(rx.search(b[i]) for i, rx in want.items())]  # fmt: skip
    return [list(names), *rows]


def html_lines(content: bytes, names: list[str], line: str) -> list[list[str]]:
    """A header row (`names`) and one row per non-blank line of the page's <pre> blocks: the
    groups of `line`, whitespace collapsed. A line that does not match raises."""
    rx = re.compile(line)
    rows: list[list[str]] = []
    page = content.decode("utf-8", errors="replace")
    for block in re.findall(r"(?is)<pre[^>]*>(.*?)</pre>", page):
        text = html.unescape(re.sub(r"<[^>]+>", "", block)).replace("\xa0", " ")
        for ln in filter(str.strip, text.splitlines()):
            m = rx.search(ln)
            if m is None:
                raise ValueError(f"html_lines: line {len(rows) + 1} does not match")
            rows.append([" ".join((g or "").split()) for g in m.groups()])
    return [names, *rows]


def html_joined_tables(tables: list[list[list[str]]], names: list[str],
                       require: Mapping[str, str] | None = None) -> list[list[str]]:  # fmt: skip
    """A header row (`names`) and the rows of every table with exactly len(names) cells whose
    `require` columns match their regexes (config html_tables)."""
    want = {names.index(k): re.compile(v) for k, v in (require or {}).items()}
    rows = [r for t in tables for r in t if len(r) == len(names)
            and all(rx.search(r[i]) for i, rx in want.items())]  # fmt: skip
    return [list(names), *rows]


def html_text_rows(content: bytes, spec: Mapping[str, Any]) -> list[list[str]]:
    """html_text_rows: a list typed as spaced text on a web page. A header row and one row per
    text line that `row` matches (one group per name in `names`); a line right after a row that
    `more` matches is the rest of the row's first column."""
    names = [str(n) for n in spec["names"]]
    row_re = re.compile(str(spec["row"]))
    more = re.compile(str(spec["more"])) if spec.get("more") else None
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", content.decode("utf-8", "replace"))
    text = " ".join(text.replace("&nbsp;", "\xa0").splitlines())
    text = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"(?i)<(br|/p|/div)\b[^>]*>", "\n", text)))
    rows: list[list[str]] = []
    open_row = False
    for line in text.split("\n"):
        m = row_re.search(line)
        if m:
            rows.append([" ".join(g.split()) for g in m.groups("")])
        elif open_row and more and more.search(line):
            rows[-1][0] += " " + " ".join(line.split())
        elif not line.strip():
            continue
        open_row = bool(m) or (open_row and bool(more and more.search(line)))
    return [names, *rows]


def text_blocks(text: str, spec: Mapping[str, Any]) -> list[list[str]]:
    """text_blocks: a header row and one row per notice (see the module docstring)."""
    fields = {str(k): re.compile(str(v), re.IGNORECASE) for k, v in spec["fields"].items()}
    need = [str(n) for n in spec.get("require") or fields]
    starts = [m.start() for m in re.finditer(str(spec["start"]), text)]
    out = [list(fields)]
    for a, b in pairwise([*starts, len(text)]):
        row = {k: _groups(rx.search(text[a:b])) for k, rx in fields.items()}
        if all(row[n] for n in need):
            out.append(list(row.values()))
    return out


def notice_text(pdf: bytes) -> str:
    """A PDF's text line by line, the runs of a line joined with no space added: a word
    processor splits words across runs ('Regardin' 'g: ') and prints its own spaces."""
    lines = ("".join(t.text for t in runs) for _, runs in pdf_lines(pdf))
    return " ".join(" ".join(lines).split())


def pdf_field_rows(pdf: bytes, spec: Mapping[str, Any]) -> list[list[str]]:
    """pdf_fields: a header row and the document's one row (none when a required field is
    missing): each field is its regex's first group (case ignored) in notice_text."""
    fields = {str(k): str(v) for k, v in spec["fields"].items()}
    text = notice_text(pdf)
    row = []
    for rx in fields.values():
        m = re.search(rx, text, re.IGNORECASE)
        row.append(" ".join((m.group(1) if m else "").split()))
    need = [list(fields).index(str(n)) for n in spec.get("require") or fields]
    return [list(fields), row] if all(row[i] for i in need) else [list(fields)]


def _groups(m: re.Match[str] | None, join: str = " ") -> str:
    """A match's groups (those that matched) joined with `join`, whitespace collapsed."""
    return " ".join(join.join(g for g in m.groups() if g).split()) if m else ""


def unwrap_lines(value: str, sep: str, full: int) -> str:
    """A value read over several lines: a line that was full (it and the next line's first word
    come to `full` characters or more) ran on, so the two are joined with a space. A shorter
    line ended there, and `sep` stays (a second owner printed under the first)."""
    out, *rest = lines = value.split(sep)
    for last, line in zip(lines, rest, strict=False):
        ran_on = len(last) + 1 + len(line.split(" ")[0]) >= full
        out += (" " if ran_on else sep) + line
    return out


# a "/" that separates names, not the parts of a date ("TR DTD 8/2/21")
SLASH = r"(?<![0-9])/|/(?![0-9])"

NOT_A_COUPLE = {
    "LLC", "INC", "CORP", "CO", "COMPANY", "LP", "LLP", "LTD", "TRUST", "TRUSTEE", "TRUSTEES",
    "ESTATE", "EST", "REVOCABLE", "IRREVOCABLE", "LIVING", "FAMILY", "LIFE", "CHURCH", "BANK",
    "FARM", "FARMS", "OF", "THE", "AND",
}  # fmt: skip


def split_couple(text: str) -> tuple[str, str | None]:
    """'Doe John F Doe Mary E' -> ('Doe John F', 'Doe Mary E'): two people of one surname, last
    name first, printed as one text. Cut only when the first word comes back exactly once, each
    side is a surname and at least one more name, and every word is a plain name (no digits, '&',
    ',', '/' or business and trust words); otherwise the text is returned whole, with None."""
    words = text.split()
    whole = " ".join(words)
    if not all(re.fullmatch(r"[A-Za-z][A-Za-z.'-]*", w) for w in words):
        return whole, None
    if NOT_A_COUPLE & {w.upper().strip(".") for w in words}:
        return whole, None
    again = [i for i, w in enumerate(words) if i and w.upper() == words[0].upper()]
    if len(again) != 1 or again[0] < 2 or len(words) - again[0] < 2:
        return whole, None
    if words[again[0] + 1].upper().strip(".") in {"JR", "SR", "II", "III", "IV"}:
        return whole, None
    return " ".join(words[: again[0]]), " ".join(words[again[0] :])


MONEY = re.compile(r"\$ ?((?:\d{1,3}(?:,\d{3})+|\d+)\.\d\d)(?!\d)")


def pdf_cost_rows(pdf: bytes, spec: Mapping[str, Any], name: str | None) -> list[list[str]]:
    """pdf_costs: a header row and one row per schedule line whose costs add up to its total."""
    ident, lot = re.compile(str(spec["id"])), re.compile(str(spec["parcel"]))
    cost_x, total_x = float(spec["cost_min_x"]), float(spec["total_min_x"])
    address_x = float(spec["address_max_x"])
    pages: dict[int, list[Text]] = {}
    for t in page_texts(pdf):
        pages.setdefault(t.page, []).append(t)
    out = [["file", "id", "parcel", "address", "amount"]]
    for _, runs in sorted(pages.items()):
        totals = [t for t in runs if t.x >= total_x and MONEY.search(t.text)]
        for total in sorted(totals, key=lambda t: -t.y):
            line = sorted((t for t in runs if abs(t.y - total.y) <= 4), key=lambda t: t.x)
            money = [Decimal(m.replace(",", "")) for t in line if t.x >= cost_x
                     for m in MONEY.findall(t.text)]  # fmt: skip
            if len(money) != 3 or money[0] + money[1] != money[2]:
                continue
            ids = [(abs(t.y - total.y), t.x, t, m) for t in runs if abs(t.y - total.y) <= 6
                   and (m := ident.search(t.text))]  # fmt: skip
            lots = [(abs(t.y - total.y), m.group(0)) for t in runs
                    if t.x < float(spec["parcel_max_x"]) and abs(t.y - total.y) <= 14
                    and (m := lot.search(t.text))]  # fmt: skip
            if not ids or not lots:
                continue
            _, _, run, found = min(ids, key=lambda i: i[:2])
            words = [run.text[found.end() :]]
            words += [t.text for t in line
                      if run.x < t.x < address_x and "$" not in t.text]  # fmt: skip
            out.append([name or "", found.group(0), min(lots)[1], " ".join(" ".join(words).split()),
                        str(money[2])])  # fmt: skip
    return out


def pdf_block_rows(pdf: bytes, spec: Mapping[str, Any]) -> list[list[str]]:
    """pdf_blocks: a header row and one row per labelled block (see the module docstring)."""
    fields: dict[str, tuple[str | None, re.Pattern[str]]] = {}
    joins: dict[str, str] = {}
    for k, v in spec["fields"].items():
        if isinstance(v, Mapping):  # {region, pattern, join}: read from that region's text
            fields[str(k)] = (str(v["region"]), re.compile(str(v["pattern"]), re.IGNORECASE))
            joins[str(k)] = str(v.get("join", " "))
        else:
            fields[str(k)] = (None, re.compile(str(v), re.IGNORECASE))
    unwrap = {
        str(k)
        for k, v in spec["fields"].items()
        if spec.get("unwrap") or (isinstance(v, Mapping) and v.get("unwrap"))
    }
    docs = {str(k): re.compile(str(v), re.IGNORECASE)
            for k, v in (spec.get("doc_fields") or {}).items()}  # fmt: skip
    carry = {str(k): re.compile(str(v)) for k, v in (spec.get("carry") or {}).items()}
    regions = {str(k): (float(v[0]), float(v[1])) for k, v in (spec.get("regions") or {}).items()}
    tight = {str(n) for n in spec.get("tight") or ()}
    start = re.compile(str(spec["start"])) if spec.get("start") else None
    end = re.compile(str(spec["end"])) if spec.get("end") else None
    last_line = re.compile(str(spec["last_line"])) if spec.get("last_line") else None
    if start is None and end is None:
        raise LienConfigError("pdf_blocks needs either start or end")
    if last_line is not None and end is not None:
        raise ValueError("pdf_blocks takes end or last_line, not both")
    drop = re.compile(str(spec["drop"])) if spec.get("drop") else None
    end_spans = bool(spec.get("end_spans"))
    crop = [float(x) for x in spec.get("crop") or ()]
    min_x = float(spec.get("min_x", float("-inf")))
    run_sep, line_sep = str(spec.get("run_sep", "")), str(spec.get("line_sep", " "))
    wrapped = bool(spec.get("join_wrapped"))
    runs_on = re.compile(str(spec["runs_on"])) if spec.get("runs_on") else None
    spaced = bool(spec.get("keep_spaces"))
    hyphens = bool(spec.get("join_hyphens"))
    unindented = bool(spec.get("join_unindented"))
    full, one_line = int(spec.get("full_line", 0)), set(spec.get("one_line") or ())
    turns = (False, True) if spec.get("rotate") == "auto" else (bool(spec.get("rotate")),)
    down = bool(spec.get("columns_down"))
    near = float(spec.get("line_tolerance", TOLERANCE))
    edges = [float(x) for x in spec.get("column_edges") or ()]
    word_gap = float(spec["word_gap"]) if "word_gap" in spec else None
    reads = {turn: [[t] for t in page_texts(pdf)] if spec.get("stream")
             else _block_lines(pdf, spec.get("columns"), turn, down, near, spec.get("pages"),
                               edges, word_gap, crop,
                               int(spec.get("first_page", 1)), bool(spec.get("columns_repeat")))
             for turn in turns}  # fmt: skip

    def starts(turn: bool) -> int:
        return sum(bool(start and start.search("".join(t.text for t in ln))) for ln in reads[turn])

    rotate = max(turns, key=starts)
    lines = reads[rotate]
    squeeze = {str(k) for k in spec.get("squeeze") or ()}
    if spec.get("drop_hyphens"):
        lines = [ln[:-1] if len(ln) > 1 and ln[-1].text.strip() == "-" else ln for ln in lines]
    if spec.get("split_after"):
        lines = _split_lines(lines, re.compile(str(spec["split_after"])))

    def text_of(chunk: list[str]) -> str:
        parts: list[str] = []
        for ln in (c for c in chunk if c.strip()):
            broken = (
                re.search(r"([A-Za-z0-9])-$", parts[-1].rstrip()) if hyphens and parts else None
            )
            if broken and re.match(r"\s*[A-Za-z0-9]", ln):
                letters = broken[1].isalpha() and ln.lstrip()[0].isalpha()
                parts[-1] = parts[-1].rstrip()[:-1] if letters else parts[-1].rstrip()
            elif parts:
                runs_on = (wrapped and parts[-1].endswith(" ")) or (
                    unindented and not ln.startswith(" "))  # fmt: skip
                parts.append(" " if runs_on else line_sep)
            if spaced:  # a fixed-width report: the spaces between columns are kept
                parts.append(ln.rstrip())
                continue
            parts.append(" ".join(ln.split()) + (" " if wrapped and ln.endswith(" ") else ""))
        return "".join(parts) if spaced else " ".join("".join(parts).split())

    doc_sep = str(spec.get("doc_run_sep", run_sep))
    # with columns_down the notice above the columns is read across the page
    prose = _block_lines(pdf, None, rotate) if down else lines
    whole = text_of([doc_sep.join(t.text for t in runs) for runs in prose])
    on_doc = [_groups(rx.search(whole)) for rx in docs.values()]
    held = dict.fromkeys(carry, "")
    blocks: list[tuple[list[list[Text]], dict[str, str]]] = []
    ended = start is None  # with `end`: the next line read begins a block
    inside = False
    open_line = False  # the line before runs on into this one
    after_last = last_line is None  # last_line: a record begins only after another's end
    for runs in lines:
        line = "".join(t.text for t in runs)
        closes = last_line is not None and bool(last_line.search(line))
        if drop is not None and drop.search(line):
            after_last = after_last or closes
            continue
        begins, after_last = last_line is None or after_last, closes
        heads = {k: _groups(rx.search(line)) for k, rx in carry.items() if rx.search(line)}
        if heads:
            held.update(heads)
            if start is None and blocks and not ended:  # text above a heading is no block
                if not end_spans:
                    blocks.pop()
                ended, inside = True, False
            continue
        partial = runs_on is not None and runs_on.search(line) is not None
        if end is None:
            opens = (
                begins
                and not open_line
                and (partial or (start is not None and bool(start.search(line))))
            )
        elif start is None:
            opens = ended
        else:
            opens = bool(line.strip()) and (ended or (not inside and bool(start.search(line))))
        open_line = partial
        if opens:
            blocks.append(([], dict(held)))
            ended, inside = False, True
        if blocks and (end is None or inside):
            blocks[-1][0].append(runs)
        if end is not None and inside:
            read = line
            if end_spans:
                so_far = [run_sep.join(t.text for t in ln if t.x >= min_x) for ln in blocks[-1][0]]
                read = text_of(so_far)
            if not end.search(read):
                continue
            ended, inside = True, False
    if start is None and blocks and not ended and not end_spans:
        blocks.pop()
    names = [*fields, *carry, *docs]
    need = [names.index(str(n)) for n in spec.get("require") or fields]
    out = [names]
    for block, heads in blocks:
        texts: dict[str | None, str] = {
            None: text_of([run_sep.join(t.text for t in runs if t.x >= min_x) for runs in block])
        }
        for name, (x0, x1) in regions.items():
            chunk = [run_sep.join(t.text for t in runs if x0 <= t.x < x1) for runs in block]
            texts[name] = "".join(c.strip() for c in chunk) if name in tight else text_of(chunk)
        row = [_groups(rx.search(texts[region]), joins.get(name, " "))
               for name, (region, rx) in fields.items()]  # fmt: skip
        if full:
            row = [
                v.replace(line_sep, " ") if k in one_line else unwrap_lines(v, line_sep, full)
                for k, v in zip(fields, row, strict=True)
            ]
        row = [
            v.replace(line_sep, " ") if k in unwrap else v for k, v in zip(fields, row, strict=True)
        ]
        row = [v.replace(" ", "") if k in squeeze else v for k, v in zip(fields, row, strict=True)]
        row += [heads[k] for k in carry] + on_doc
        if all(row[i] for i in need):
            out.append(row)
    return out


NY_PRINT_KEY = re.compile(
    r"([0-9]{1,3})\.([0-9]{1,3})?-([0-9]{1,4})-([0-9]{1,3})(?:\.([0-9]{1,3})?)?(?:[/-]([0-9]{1,4}))?"
)


def ny_sbl(print_key: str, decimal: bool = False) -> str:
    """A New York tax map number as printed ('104.00-1-26.5', '95.00-3-27./0001') as the
    State's 20-digit SBL: section 3, subsection 3, block 4, lot 3, sublot 3, suffix 4 digits,
    each filled with zeros on the left. SWIS + SBL is ny.statewide.parcels' SWIS_SBL_ID.
    decimal: the county's sublot is a decimal fraction, filled on the right ('7.02' is 007 020,
    '7.2' is 007 200; Oswego), not a count (Schuyler and Ulster: '7.2' is 007 002).
    Spaces are ignored; blank when the text is not a tax map number in that form."""
    m = NY_PRINT_KEY.fullmatch("".join(print_key.split()))
    if not m:
        return ""
    parts = [g or "" for g in m.groups()]
    if decimal:
        parts[4] = parts[4].ljust(3, "0")
    return "".join(g.zfill(n) for g, n in zip(parts, (3, 3, 4, 3, 3, 4), strict=True))


def _split_lines(lines: list[list[Text]], after: re.Pattern[str]) -> list[list[Text]]:
    """Cut each line's text after every match, so two records printed side by side as one
    line are two lines (each one run at the line's x)."""
    out: list[list[Text]] = []
    for runs in lines:
        line = "".join(t.text for t in runs)
        cuts = [0, *(m.end() for m in after.finditer(line)), len(line)]
        parts = [line[i:j] for i, j in pairwise(cuts) if line[i:j].strip()]
        out += [[Text(runs[0].x, runs[0].y, p, runs[0].page)] for p in parts]
    return out


MONTH_NAMES = ("january", "february", "march", "april", "may", "june", "july", "august",
               "september", "october", "november", "december")  # fmt: skip


def month_period(text: str) -> date | None:
    """A 'Month YYYY' period ('November 2026', 'Nov 2026', 'Nov-26') as the first day of that
    month, or None when the text is not one."""
    m = re.fullmatch(r"\s*([A-Za-z]{3,9})\.?(?:\s+|-)((?:20)?[0-9]{2})\s*", text)
    if not m:
        return None
    name = m.group(1).lower()
    for i, month in enumerate(MONTH_NAMES, start=1):
        if name in (month, month[:3]):
            return date(int(m.group(2)[-2:]) + 2000, i, 1)
    return None


COLUMN_SLACK = 3.0  # points: a run starting this far left of a column's edge is still in it


def _block_lines(
    pdf: bytes, columns: Any, rotate: bool, down: bool = False, tolerance: float = TOLERANCE,
    pages: Any = None, fixed: Sequence[float] = (), gap: float | None = None,
    crop: Sequence[float] = (), first_page: int = 1, repeat: bool = False,
) -> list[list[Text]]:  # fmt: skip
    """pdf_blocks' text lines (runs left to right), page by page, top to bottom. rotate: the
    page is printed sideways (a report turned to landscape), so each run's position is turned
    back first. columns: a regex; on a page with runs matching it, their x positions are the
    columns' left edges and the page is read column by column (a page without any is one
    column); a list gives the edges themselves, the same on every page. down: each column is
    read through every page before the next column. tolerance: how far below a line's first run
    another still belongs to it (points). pages: a regex; only pages whose text (in reading
    order) matches it are read. fixed: the columns' left edges on every page too, but each
    run's x is then counted from its column's edge. gap: a run that starts more than this after
    the end of the one before it is given a leading space (runs the font gives no width for
    always are). crop: runs outside [x0, x1) are not read. first_page: the
    page (from 1) read first, the pages before it after the last.
    repeat: a page without any `columns` run has the columns of the page with the most."""
    texts = page_texts(pdf, advance=True) if gap is not None else page_texts(pdf)
    if crop:
        texts = [t for t in texts if crop[0] <= t.x < crop[1]]
    if first_page > 1:
        after = max((t.page for t in texts), default=0) + 1
        texts = [
            Text(t.x, t.y, t.text, t.page + after, t.end) if t.page < first_page - 1 else t
            for t in texts
        ]
    if pages:
        wanted = re.compile(str(pages), re.IGNORECASE)
        by_page: dict[int, list[str]] = {}
        for t in sorted(texts, key=lambda t: (-round(t.y), t.x)):  # as read, not as stored
            by_page.setdefault(t.page, []).append(t.text)
        keep = {n for n, runs in by_page.items() if wanted.search(" ".join(" ".join(runs).split()))}
        texts = [t for t in texts if t.page in keep]
    if rotate:
        texts = [Text(t.y, -t.x, t.text, t.page) for t in texts]
    edges: dict[int, list[float]] = {}
    if isinstance(columns, list):
        edges = {t.page: [float(x) for x in columns] for t in texts}
    head = re.compile(str(columns)) if columns and not edges else None
    if head is not None:
        for t in texts:
            if head.search(t.text):
                edges.setdefault(t.page, []).append(t.x)
    # a page whose headings miss some columns (one printed in an unreadable font, or a short
    # last page) takes the edges of the page with the most, when all its own edges are among them
    most: list[float] = max(edges.values(), key=len) if edges else []
    full = sorted(most)
    for page, own in edges.items():
        if len(own) < len(full) and all(min(abs(x - f) for f in full) <= COLUMN_SLACK for x in own):
            edges[page] = full
    if repeat:
        edges = {t.page: edges.get(t.page, full) for t in texts}
    groups: dict[tuple[int, int], list[Text]] = {}
    for t in texts:
        cuts = sorted(fixed or edges.get(t.page, []))
        col = max((i for i, x in enumerate(cuts) if x - COLUMN_SLACK <= t.x), default=0)
        if fixed:
            end = None if t.end is None else t.end - cuts[col]
            t = Text(t.x - cuts[col], t.y, t.text, t.page, end)
        groups.setdefault((t.page, col), []).append(t)
    out: list[list[Text]] = []
    for key in sorted(groups, key=lambda k: (k[1], k[0]) if down else k):
        lines: list[list[Text]] = []
        top = 0.0  # baseline of the line being built
        for t in sorted(groups[key], key=lambda t: -t.y):
            if lines and top - t.y <= tolerance:
                lines[-1].append(t)
            else:
                lines.append([t])
                top = t.y
        out += [sorted(ln, key=lambda t: t.x) for ln in lines]
    if gap is not None:
        out = [[ln[0], *(_spaced(a, b, gap) for a, b in pairwise(ln))] for ln in out]
    return out


def _spaced(before: Text, run: Text, gap: float) -> Text:
    if before.end is not None and run.x - before.end <= gap:
        return run
    return Text(run.x, run.y, " " + run.text, run.page, run.end)


def same_header_tables(tables: list[list[list[str]]]) -> list[list[str]]:
    """One table from a list printed as many (a page or column each, under the same header):
    the first table, then the rows of every later one whose header is the first's."""
    parts = [t for t in tables if t and t[0] == tables[0][0]]
    return parts[0][:1] + [r for t in parts for r in t[1:]] if parts else []


def html_tables(content: bytes) -> tuple[list[list[list[str]]], str]:
    """(tables, page text) of an HTML page, read with the standard library parser."""
    p = _TableParser()
    p.feed(content.decode("utf-8", errors="replace"))
    p.close()
    return p.tables, " ".join(" ".join(p.text).split())


def text_date(text: str | None, after: str = "") -> str | None:
    """The first M/D/YYYY or 'Month D, YYYY' date in text after the marker `after` (case
    ignored), as an ISO date; None when there is none or it is not a real date."""
    s = text or ""
    at = s.lower().find(after.lower()) if after else 0
    if at < 0:
        return None
    s = s[at + len(after) :]
    us, long = US_DATE.search(s), LONG_DATE.search(s)
    try:
        if us and (long is None or us.start() < long.start()):
            return date(int(us[3]), int(us[1]), int(us[2])).isoformat()
        if long:
            return date(int(long[3]), MONTH_NUMBER[long[1].lower()], int(long[2])).isoformat()
        day = DAY_FIRST.search(s)
        if day:
            return date(int(day[3]), MONTH_NUMBER[day[2].lower()], int(day[1])).isoformat()
    except ValueError:
        return None
    return None


HIDDEN_INPUT = re.compile(r"""<input[^>]*type=["']hidden["'][^>]*>""", re.IGNORECASE)


def form_hidden_fields(page: str) -> dict[str, str]:
    """The page's hidden form fields (an ASP.NET form's state), {name: value}."""
    out: dict[str, str] = {}
    for tag in HIDDEN_INPUT.findall(page):
        name = re.search(r"""\bname=["']([^"']*)["']""", tag)
        value = re.search(r"""\bvalue=["']([^"']*)["']""", tag)
        if name:
            out[name.group(1)] = html.unescape(value.group(1)) if value else ""
    return out


US_DATE_TIME = re.compile(
    r"(\d{1,2}([/-])\d{1,2}\2\d{4})(?:\s+\d{1,2}:\d{2}(?::\d{2})?\s*(?:[AP]M)?)?", re.IGNORECASE
)


def us_date(value: Any) -> str | None:
    """'08/20/2025' -> '2025-08-20', also with a time of day after it ('12/04/2026 10:00 AM',
    as sheriff sale listings print the sale) or with dashes ('12-04-2026'); text that is not
    one such date -> None."""
    m = US_DATE_TIME.fullmatch(_text(value) or "")
    return text_date(m.group(1).replace("-", "/")) if m else None


US_SHORT_DATE = re.compile(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4}|\d{2})")


def us_short_date(value: Any, today: date) -> str | None:
    """'02/02/21' -> '2021-02-02': a two-digit year is 20YY, or 19YY when 20YY would be more
    than a year after `today`; a four-digit year, printed by the same list on newer rows
    ('09/23/2026'), is taken as printed; text that is not one such date (or not a real date)
    -> None."""
    m = US_SHORT_DATE.fullmatch((_text(value) or "").strip())
    if not m:
        return None
    year = int(m[3]) if len(m[3]) == 4 else 2000 + int(m[3])
    if len(m[3]) == 2 and year > today.year + 1:
        year -= 100
    try:
        return date(year, int(m[1]), int(m[2])).isoformat()
    except ValueError:
        return None


def excel_date(value: Any) -> str | None:
    """An Excel serial day number (45478) as an ISO date; other text unchanged or None."""
    try:
        n = float(str(value))
    except ValueError:
        return _text(value)
    if not 1 <= n < 2_958_466:  # 1900-01-01 .. 9999-12-31
        return None
    return (EXCEL_EPOCH + timedelta(days=int(n))).isoformat()


CAPTION_VS = re.compile(r"\s+vs?\.?\s+", re.IGNORECASE)
ADDRESS_TAIL = re.compile(r"^(?P<state>[A-Z]{2})\.?\s+(?P<zip>[0-9]{5})(?:-[0-9]{4})?$")
CITY_TAIL = re.compile(
    r"^(?P<city>.*?[^\s,])[\s,]+(?P<state>[A-Z]{2})\.?,?\s*(?P<zip>[0-9]{5})(?:-?[0-9]{1,4})?$"
)


CITY_ST_ZIP = re.compile(
    r"^(?P<city>[A-Z .'-]+?)\s+(?P<state>[A-Z]{2})\s+(?P<zip>[0-9]{5})(?:-?[0-9]{4})?$"
)
STREET_ZIP = re.compile(r"^(?P<line1>.*?[^\s,])[\s,]+(?P<zip>[0-9]{5})(?:-[0-9]{4})?$")


def split_address(text: str | None, form: str = "comma") -> dict[str, str | None]:
    """'100 Test Road, Brick, NJ 08723' -> line1, city, state, zip. form slash reads
    '100 NW TEST PL / GAINESVILLE FL 32653-1251', city_state_zip 'Acton, MA 01720' (no
    street line). A slash address missing its slash ('100 TEST ST JACKSONVILLE FL 32254')
    keeps street and city together as line1, with state and zip split off. Anything else
    keeps the whole text as line1 rather than guessing."""
    full = _text(text)
    if form == "slash" and full:
        line, _, rest = full.rpartition(" / ")
        m = CITY_TAIL.match(rest.upper())
        if m and line.strip():
            return {"line1": line.strip(), "city": rest[: m.end("city")].strip(),
                    "state": m["state"], "zip": m["zip"]}  # fmt: skip
        if m:  # no slash: the city cannot be told from the street
            return {"line1": rest[: m.end("city")].strip(), "city": None,
                    "state": m["state"], "zip": m["zip"]}  # fmt: skip
    if form == "city_st_zip" and full:  # 'BATAVIA OH 45103' (no comma, no street)
        m = CITY_ST_ZIP.match(full.upper())
        if m:
            return {"line1": None, "city": m["city"].strip(), "state": m["state"],
                    "zip": m["zip"]}  # fmt: skip
    if form == "street_zip" and full:  # '100 Test Ave. 40210' (no city or state)
        m = STREET_ZIP.match(full)
        if m:
            return {"line1": m["line1"], "city": None, "state": None, "zip": m["zip"]}
    if form == "street_city" and full and "," in full:  # '100 S TEST, MARION'
        line, city = full.rsplit(",", 1)
        if line.strip() and city.strip():
            return {"line1": line.strip(), "city": city.strip(), "state": None, "zip": None}
    if form == "street_city_state" and full and "," in full:
        got = _street_city_state(full)
        if got is not None:
            return got
    if form == "city_state_zip" and full and "," in full:
        city, rest = full.rsplit(",", 1)
        m = ADDRESS_TAIL.match(rest.strip().upper())
        if m and city.strip():
            return {"line1": None, "city": city.strip(), "state": m["state"], "zip": m["zip"]}
    parts = [p.strip() for p in (full or "").split(",") if p.strip()]
    tail = ADDRESS_TAIL.match(parts[-1].upper()) if len(parts) >= 3 else None
    if tail is None:
        return {"line1": full, "city": None, "state": None, "zip": None}
    return {"line1": ", ".join(parts[:-2]), "city": parts[-2], "state": tail["state"],
            "zip": tail["zip"]}  # fmt: skip


def mail_lines(lines: Sequence[Any]) -> tuple[str | None, str | None]:
    """(street, city line) of a mailing address printed over several fields, whose city moves
    down a field when a 'C/O ...' line comes first: the last filled line is the city, state
    and ZIP, and the line before it the street, unless that is the C/O line itself."""
    filled = [t for t in (_text(v) for v in lines) if t]
    street = filled[-2] if len(filled) > 1 else None
    if street and re.match(r"C/O\b", street, re.IGNORECASE):
        street = None
    return street, filled[-1] if filled else None


COUNTRY = re.compile(r"^(USA|US|UNITED STATES(?: OF AMERICA)?)$")
STATE_ZIP = re.compile(r"^(?P<state>[A-Z]{2})\.?(?:\s+(?P<zip>[0-9]{5})(?:-?[0-9]{4})?)?$")
CITY_STATE = re.compile(r"^(?P<city>.*?[^\s,])\s+(?P<state>[A-Z]{2})\.?"
                        r"(?:\s+(?P<zip>[0-9]{5})(?:-?[0-9]{4})?)?$")  # fmt: skip


def _street_city_state(full: str) -> dict[str, str | None] | None:
    """A geocoder's comma-separated address: 'line1, City, ST, 12345, USA',
    'line1, City, ST 12345' or 'line1, CITY  ST' (zip and country optional). None when the
    text does not end in a two-letter state."""
    parts = [" ".join(p.split()) for p in full.split(",") if p.strip()]
    if parts and COUNTRY.match(parts[-1].upper()):
        parts = parts[:-1]
    zip5 = None
    if len(parts) >= 3 and re.fullmatch(r"[0-9]{5}(?:-?[0-9]{4})?", parts[-1]):
        zip5 = parts[-1][:5]
        parts = parts[:-1]
    if len(parts) >= 3 and (m := STATE_ZIP.match(parts[-1].upper())):
        line = ", ".join(parts[:-2])
        return {"line1": line, "city": parts[-2], "state": m["state"],
                "zip": m["zip"] or zip5}  # fmt: skip
    if len(parts) >= 2 and (c := CITY_STATE.match(parts[-1].upper())):
        city = parts[-1][: c.end("city")].strip()
        return {"line1": ", ".join(parts[:-1]), "city": city, "state": c["state"],
                "zip": c["zip"] or zip5}  # fmt: skip
    return None


_NAME_SUFFIX = re.compile(r"(?:JR|SR|II|III|IV|V)\.?", re.IGNORECASE)
_VESTING = re.compile(r"(?:as|an?)\s.*|(?:in\s)?joint\s+tenan.*|husband|wife", re.IGNORECASE)


def split_people(text: str) -> list[str]:
    """The people in one cell ('Jane A Doe, John Doe Jr and Ann Roe'), split at commas, 'and'
    and '&'. The cell stays whole when it, or any piece, reads as an organization, or when a
    piece other than a suffix (', Jr.', kept on the name before it) is a single word: a company
    name holds commas and 'and' too ('ROE, DOE AND COMPANY LLC'), and so does 'DOE, JANE'. How
    title is held ('as joint tenants', 'a married man') is not a name and is dropped."""
    whole = " ".join(text.split()).strip(" ,;")
    if classify(whole).party_kind == "org":
        return [whole]
    out: list[str] = []
    for piece in re.split(r"\s*[,;]\s*(?:and\s+)?|\s+and\s+|\s*&\s*", whole, flags=re.IGNORECASE):
        if out and _NAME_SUFFIX.fullmatch(piece):
            out[-1] = f"{out[-1]} {piece}"
        elif out and _VESTING.fullmatch(piece):
            continue
        elif len(piece.split()) < 2 or classify(piece).party_kind == "org":
            return [whole]
        else:
            out.append(piece)
    return out


class LienAdapter(Adapter):
    config: ClassVar[LienConfig]
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "api"
    page_size: ClassVar[int] = 50_000
    pii_fields: ClassVar[tuple[str, ...]] = ()  # set per source from its config
    append_polls: ClassVar[bool] = False  # config append_polls (equity.lake.drop_known)
    single_store: ClassVar[bool] = False  # config single_store (equity.lake.build)

    def __init__(self, client: PoliteClient | None = None) -> None:
        ua = str(self.config.get("user_agent") or USER_AGENT)
        gap = float(self.config.get("min_interval_s") or 1.0)
        if client is None and self.config.get("report_viewer"):
            jar = CookieTransport()  # the report lives in the ASP.NET session
            client = PoliteClient(min_interval_s=gap, user_agent=ua, timeout_s=600.0,
                                  transport=jar.get, post_transport=jar.post)  # fmt: skip
        elif client is None and self.api in SEARCH_APIS:
            client = session_client(ua)
        elif client is None and self.config.get("search_export"):
            session = SessionTransport()
            client = PoliteClient(min_interval_s=max(gap, 2.0), user_agent=ua,
                                  transport=session.get, post_transport=session.post)  # fmt: skip
        self.client = client or PoliteClient(min_interval_s=gap, user_agent=ua)
        self._cpt_parcels: list[str] | None = None  # api nd_cpt: the county's parcel numbers
        self._site_links: dict[str, list[tuple[str, str]]] = {}

    def source_row(self) -> Mapping[str, Any]:
        t = self.config["terms"]
        return {
            "source_id": self.source_id,
            "kind": "recorder",
            "jurisdiction": self.config.get("county_fips") or self.config["state"],
            "access_method": ACCESS.get(self.api, "api"),
            "base_url": self.base_url,
            "terms_url": t.get("url"),
            "terms_summary": self.restricted() + t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t.get("robots_checked_on", t["checked_on"]),
            "cost_model": t["cost_model"],
        }

    def restricted(self) -> str:
        """'RESTRICTED[tag,...] ' for a config with use_restrictions, else ''."""
        raw = self.config.get("use_restrictions") or self.config["terms"].get("use_restrictions")
        tags = sorted(str(x) for x in raw or ())
        return f"RESTRICTED[{','.join(tags)}] " if tags else ""

    @property
    def api(self) -> str:
        return str(self.config.get("api", "socrata"))

    @property
    def base_url(self) -> str:
        if self.api == "ckan":
            return f"{self.config['portal']}/datastore/{self.config['resource_id']}"
        if self.api == "arcgis":
            return str(self.config.get("layer_url") or self.config["layer_urls"][0])
        if self.api in (*FILE_APIS, *SEARCH_APIS, "listing", "nd_cpt"):
            return str(self.config["url"])
        if self.api == "carto":
            return f"{self.config['carto']}?table={self.config['table']}"
        return f"{self.config['portal']}/resource/{self.config['dataset']}.json"

    @classmethod
    def change_targets(cls) -> tuple[tuple[str, str], ...] | None:
        """The layers or dataset an arcgis or socrata config reads. None when its rows depend
        on more than that data: on the fetch date (past_due_days drops bills not yet past due
        on the day read), on another table (enrich), or when it is held for the owner."""
        cfg = cls.config
        api = str(cfg.get("api", "socrata"))
        if (cfg.get("past_due_days") is not None or cfg.get("enrich")
                or cfg.get("terms_approved", True) is not True):  # fmt: skip
            return None
        if api == "arcgis":
            return tuple(("arcgis", str(u)) for u in cfg.get("layer_urls") or [cfg["layer_url"]])
        if api == "socrata":
            return (("socrata", f"{cfg['portal']}/api/views/{cfg['dataset']}.json"),)
        return None

    @property
    def held(self) -> bool:
        """True while the config waits on the owner's ruling on the site's terms."""
        return self.config.get("terms_approved", True) is not True  # absent: no question

    def partitions(self) -> Iterator[dict[str, str]]:
        if self.held:
            raise LienConfigError(f"{self.source_id}: terms_approved is not set (owner "
                                  "decision pending: see the TODO in its terms)")  # fmt: skip
        if self.api == "arcgis" and self.config.get("layer_urls"):
            for i in range(len(self.config["layer_urls"])):
                yield {"layer": str(i)}  # one partition per layer, the whole layer
            return
        if self.config.get("partition") == "none":
            yield {}  # the whole (filtered) dataset in one fetch
            return
        if self.api == "listing":
            for key in self.config.get("sites") or {"all": None}:
                yield {"site": str(key)}  # one county's site (or the one page), in full
            return
        if self.api in FILE_APIS and self.config.get("files"):
            for key in self.config["files"]:
                yield {"file": str(key)}  # one county's file, in full
            return
        if self.api == "nd_cpt":
            for i in range(int(self.config["slices"])):
                yield {"slice": str(i)}  # a run of the county's sorted parcel numbers
            return
        if self.api in FILE_APIS and (self.config.get("link_from") or {}).get("all"):
            for key in dict(self.file_links()):
                yield {"file": key}  # one file per period, each replaced in full
            return
        if self.config.get("search_export"):
            for value in self.config["search_export"]["values"]:
                yield {"file": str(value)}  # one search's export, replaced in full
            return
        if self.api in FILE_APIS and self.config.get("file_years"):
            for y in range(int(self.config["file_years"]), datetime.now(UTC).year + 1):
                yield {"file": str(y)}  # one file per year, each replaced in full
            return
        if self.api in FILE_APIS or self.config.get("single_partition"):
            yield {"file": "all"}  # one file or dataset, replaced in full each update
            return
        if self.api == "arcgis" and self.config.get("partition") == "oid":
            yield from self.oid_windows()
            return
        if self.api == "gsa_export" and not self.config.get("date_fields"):
            yield {"file": "all"}
            return
        if self.api == "tn_trustee":  # by the last character of the map number
            for ends in (*"0123456789", *TN_LETTERS):
                yield {"ends": ends}
            return
        if self.api == "wv_sheriff":
            for d in self.config["districts"]:
                yield from self._district_parts(str(d))
            return
        if self.api == "va_treasurer":
            yield from va_treasurer.partitions(int(self.config["accounts"]))
            return
        if self.api == "nj_wipp":
            yield from nj_wipp.partitions([str(b) for b in self.config["starts"]])
            return
        if self.api == "salt_lake_tax":
            yield from salt_lake_tax.partitions()
            return
        if self.api == "qpaybill":  # by tax year; the running year's bills are not late yet
            this_year = datetime.now(UTC).year
            for y in range(this_year - qpaybill.YEARS, this_year):
                yield {"year": str(y)}
            return
        if self.api in ("itax", "eagle_treasurer"):
            for i in range(int(self.config["slices"])):
                yield {"slice": str(i), "slices": str(self.config["slices"])}
            return
        if self.api in SEARCH_APIS:
            start = date.fromisoformat(str(self.config["first_day"]))
            for y in range(start.year, datetime.now(UTC).year + 1):
                yield {"from": str(max(start, date(y, 1, 1))), "to": f"{y + 1}-01-01"}
            return
        first = int(self.config.get("first_year", 1990))
        last = datetime.now(UTC).year
        for y in range(first, last + 1):
            if self.config.get("partition", "year") == "month":
                for m in range(1, 13):
                    yield {"from": f"{y}-{m:02d}-01",
                           "to": f"{y + (m == 12)}-{m % 12 + 1:02d}-01"}  # fmt: skip
            else:
                yield {"from": f"{y}-01-01", "to": f"{y + 1}-01-01"}

    def split_partition(self, params: Mapping[str, str]) -> list[dict[str, str]]:
        """Pieces of an unfinished partition for `lake replan`: tn_trustee's letters, or a
        wv_sheriff district as config `parts` cuts it."""
        if self.api == "wv_sheriff" and "part" not in params:
            return self._district_parts(params["district"])
        ends = params.get("ends", "") if self.api == "tn_trustee" else ""
        if len(ends) < 2:
            return [dict(params)]
        pieces = TN_LETTERS if ends == "A-Z" else tuple(ends)
        return [{**params, "ends": piece} for piece in pieces]

    def oid_windows(self) -> Iterator[dict[str, str]]:
        """Half-open object id windows covering the layer (partition: oid)."""
        oid = str((self.config.get("order_by") or ["OBJECTID"])[0])
        stats = json.dumps([
            {"statisticType": "min", "onStatisticField": oid, "outStatisticFieldName": "lo"},
            {"statisticType": "max", "onStatisticField": oid, "outStatisticFieldName": "hi"},
        ])  # fmt: skip
        body = get_json(self.client, str(self.config["layer_url"]) + "/query",
                        {"where": self.config.get("where") or "1=1", "outStatistics": stats,
                         "f": "json"})  # fmt: skip
        feats = body.get("features") or [{}]
        attrs = {str(k).lower(): v for k, v in (feats[0].get("attributes") or {}).items()}
        if attrs.get("lo") is None or attrs.get("hi") is None:
            raise LienConfigError(f"{self.source_id}: no object id range: {body}")
        step = int(self.config.get("oid_window", 2000))
        for start in range(int(attrs["lo"]), int(attrs["hi"]) + 1, step):
            yield {"oid_min": str(start), "oid_max": str(start + step)}

    @property
    def ckan(self) -> bool:
        return self.api == "ckan"

    def where(self, params: Mapping[str, str]) -> str:
        clauses = [f"({self.config['where']})"] if self.config.get("where") else []
        f = self.config["date_field"]
        if "oid_min" in params and self.api == "arcgis":
            oid = str((self.config.get("order_by") or ["OBJECTID"])[0])
            first, end = int(params["oid_min"]), int(params["oid_max"])
            clauses.append(f"{oid} >= {first} AND {oid} < {end}")
        elif "from" in params and self.api == "arcgis":
            lo, hi = (
                (f"'{params['from']}'", f"'{params['to']}'")
                if self.config.get("date_is_text")
                else (f"DATE '{params['from']}'", f"DATE '{params['to']}'")
            )
            clauses.append(f"{f} >= {lo} AND {f} < {hi}")
        elif "from" in params and self.config.get("year_number"):
            # A year held as a number: the window's years (from repo config, never fetched data).
            clauses.append(f"{f} >= {int(params['from'][:4])} AND {f} < {int(params['to'][:4])}")
        elif "from" in params:
            t = "" if self.api in ("ckan", "carto") else "T00:00:00"  # SQL: plain dates
            if self.ckan and not re.fullmatch(r"[a-z_][a-z0-9_]*", f):
                f = f'"{f}"'  # CKAN SQL folds unquoted names to lower case ("SALEDATE")
            clauses.append(f"{f} >= '{params['from']}{t}' AND {f} < '{params['to']}{t}'")
        return " AND ".join(clauses) or "1=1"

    def _ckan_rows(self, where: str, limit: int | None) -> tuple[list[dict[str, Any]], datetime]:
        """CKAN DataStore SQL, paged in _id order (WPRDC and other CKAN portals)."""
        url = f"{self.config['portal']}/api/3/action/datastore_search_sql"
        page = limit or 10_000
        rows: list[dict[str, Any]] = []
        res = self.config["resource_id"]
        while True:
            # resource_id and the date window come from repo config, never from fetched data.
            n = len(rows)
            sql = f'SELECT * FROM "{res}" WHERE {where} ORDER BY _id LIMIT {page} OFFSET {n}'  # noqa: S608
            resp = self.client.get(url, {"sql": sql})
            body = json.loads(resp.content)
            if resp.status != 200 or not body.get("success"):
                raise LienConfigError(f"{self.source_id}: CKAN query failed: {body.get('error')}")
            # _full_text is CKAN's search index of the row (every word, names included): not
            # data, and it would carry names past fixture pseudonymization.
            got = [{k: v for k, v in r.items() if k != "_full_text"}
                   for r in body["result"]["records"]]  # fmt: skip
            rows += got
            if limit or len(got) < page:
                return rows, resp.retrieved_at

    def _carto_rows(self, where: str, limit: int | None) -> tuple[list[dict[str, Any]], datetime]:
        """Carto SQL API (Philadelphia and others), paged by LIMIT/OFFSET in order_by order."""
        url = str(self.config["carto"])
        page = limit or 10_000
        cols = ", ".join(self.config.get("select") or ["*"])
        order = ", ".join(self.config.get("order_by") or ["cartodb_id"])
        rows: list[dict[str, Any]] = []
        while True:
            # Table, columns and the date window come from repo config, never from fetched data.
            sql = (f"SELECT {cols} FROM {self.config['table']} WHERE {where} "  # noqa: S608
                   f"ORDER BY {order} LIMIT {page} OFFSET {len(rows)}")  # fmt: skip
            resp, body = self._carto_get(url, sql)
            got = body["rows"]
            rows += got
            if limit or len(got) < page:
                return rows, resp.retrieved_at

    def _carto_get(self, url: str, sql: str) -> tuple[Any, dict[str, Any]]:
        """One Carto query; a query_wait_timeout (the shared server is busy) is retried with
        the client's backoff, any other error raised."""
        attempt = 0
        while True:
            resp = self.client.get(url, {"q": sql})
            body = json.loads(resp.content)
            if resp.status == 200 and "rows" in body:
                return resp, body
            busy = "query_wait_timeout" in str(body.get("error"))
            if not busy or attempt >= self.client.retries:
                raise LienConfigError(f"{self.source_id}: Carto query failed: {body.get('error')}")
            self.client.sleep(self.client.backoff_s * 2**attempt)
            attempt += 1

    def _arcgis_query(self, where: str, page: int, layer: str | None = None) -> ArcGISQuery:
        urls = self.config.get("layer_urls")
        if urls:
            index = int(layer or 0)
            if not 0 <= index < len(urls):
                raise LienConfigError(f"{self.source_id}: no layer {index}")
            url = str(urls[index])
        else:
            url = str(self.config["layer_url"])
        return ArcGISQuery(url, where,
                           tuple(self.config.get("select") or ("*",)),
                           tuple(self.config.get("order_by") or ("OBJECTID",)),
                           page)  # fmt: skip

    def _links_on(
        self, page_url: str, pattern: str, label: str | None = None
    ) -> list[tuple[str, str]]:
        """(key, absolute url) of every link on the page whose href matches `pattern` (and whose
        words match `label`, when given), in page order. The key is the pattern's first
        group (the whole match when it has none). Spaces and other unsafe characters in the
        href are %-quoted."""
        page = self.client.get(page_url)
        if page.status != 200:
            raise LienConfigError(f"{self.source_id}: HTTP {page.status} from {page_url}")
        page_text = page.content.decode("utf-8", errors="replace")
        # Relative links resolve against the page's <base href> when it has one, as browsers
        # resolve them (Cobb County's page links its PDF relative to its base).
        base_tag = re.search(
            r"""<base\s[^>]*href\s*=\s*["']([^"']+)["']""", page_text, re.IGNORECASE
        )
        base = urllib.parse.urljoin(page_url, base_tag.group(1)) if base_tag else page_url
        out: list[tuple[str, str]] = []
        for link in re.finditer(r"""href\s*=\s*["']([^"']+)["']""", page_text, re.IGNORECASE):
            href = link.group(1)
            if label is not None:
                shown = re.match(r"(?is)[^>]*>(.*?)</a>", page_text[link.end() : link.end() + 2000])
                words = re.sub(r"<[^>]+>", " ", shown.group(1)) if shown else ""
                if not re.search(label, " ".join(html.unescape(words).split())):
                    continue
            # A backslash in an http(s) href is a path separator, as browsers read it
            # ('assets\documents\A-F.pdf').
            href = html.unescape(href).replace("\\", "/")
            m = re.search(pattern, href)
            if m:
                url = urllib.parse.urljoin(base, href)
                key = m.group(1) if m.groups() else m.group(0)
                out.append((key, urllib.parse.quote(url, safe=":/?&=%#+,;@()~")))
        return out

    def _search_export(self, value: str) -> Response:
        """search_export: the export file of one search (see the module docstring)."""
        spec = self.config["search_export"]
        url = str(self.config["url"])
        page = self.client.get(url)
        steps = (
            {str(k): str(v) for k, v in spec["submit"].items()},
            {"__EVENTTARGET": str(spec["target"]), "__EVENTARGUMENT": ""},
        )
        for step in steps:
            if page.status != 200:
                raise LienConfigError(f"{self.source_id}: HTTP {page.status} from {page.url}")
            text = page.content.decode("utf-8", errors="replace")
            hidden = {k: html.unescape(v) for k, v in HIDDEN.findall(text)}
            page = self.client.post_form(url, {**hidden, str(spec["field"]): value, **step})
        if page.content.lstrip()[:1] == b"<":
            raise LienConfigError(f"{self.source_id}: search {value!r} answered with a page")
        return page

    def file_links(self) -> list[tuple[str, str]]:
        """link_from.all: (key, url) of every matching link on link_from.page (and on the pages
        of link_from.also), first per key."""
        spec = self.config["link_from"]
        found: dict[str, str] = {}
        for one in [spec, *(spec.get("also") or [])]:
            for key, url in self._links_on(str(one["page"]), str(one["pattern"]), one.get("text")):
                found.setdefault(key, url)
        return list(found.items())

    def file_url(self, key: str | None = None) -> str:
        """The file to download: config url, or the link found on link_from.page (the first,
        the last with pick: last, the latest month with pick: latest; with a key: the link for
        that key, link_from.all), then each `then` hop's link on the page found before it."""
        files = self.config.get("files")
        if files:
            return str(files[key or next(iter(files))])
        spec = self.config.get("link_from")
        if self.config.get("file_years"):
            year = key if key and key.isdigit() else str(datetime.now(UTC).year)
            return str(self.config["url"]).replace("{year}", year)
        if not spec:
            return str(self.config["url"])
        if spec.get("also") and key is not None and key != "all":
            found = dict(self.file_links())
            if key not in found:
                raise LienConfigError(f"{self.source_id}: no link for file {key!r}")
            return found[key]
        url = str(spec["page"])
        for i, hop in enumerate([spec, *(spec.get("then") or [])]):
            links = self._links_on(url, str(hop["pattern"]), hop.get("text"))
            if i == 0 and key is not None and spec.get("all") and key != "all":
                links = [(k, u) for k, u in links if k == key]
            if hop.get("pick") == "latest":
                dated = [(d, u) for d, u in ((month_period(k), u) for k, u in links) if d]
                links = [("", max(dated, key=lambda du: du[0])[1])] if dated else []
            if not links:
                raise LienConfigError(f"{self.source_id}: no link matching {hop['pattern']!r}")
            url = links[-1][1] if hop.get("pick") == "last" else links[0][1]
        return url

    def _enrich(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Config enrich: {carto, table, key, field, columns} or {arcgis: layer url, key, field,
        columns}: look the row's `field` up as `key` in a Carto SQL table or another ArcGIS
        layer and add `columns` (first match in key order wins). Used when a source names a
        case but its owner and parcel live in another public table."""
        spec = self.config.get("enrich")
        if not spec or not rows:
            return rows
        if isinstance(spec, list) or spec.get("socrata"):
            for one in spec if isinstance(spec, list) else [spec]:
                rows = self._enrich_socrata(rows, one)
            return rows
        field = str(spec["field"])
        width = int(spec.get("zfill") or 0)

        def look(v: Any) -> str:
            return str(v).strip().zfill(width) if width else str(v)

        keys = sorted({look(r[field]) for r in rows if r.get(field) not in (None, "")})
        hits: dict[str, list[dict[str, Any]]] = {}
        cols = [str(c) for c in spec["columns"]]
        if spec.get("arcgis") and spec.get("whole_layer") and len(keys) > ENRICH_LOOKUP_MAX:
            hits = self._arcgis_table(spec, cols)
        else:
            # ArcGIS Online answers 404 to a GET past ~2,000 characters: 50 keys per lookup.
            step = 50 if spec.get("arcgis") else 200
            for i in range(0, len(keys), step):
                # Table and column names come from repo config; keys quoted with '' doubled.
                quoted = ", ".join("'" + k.replace("'", "''") + "'" for k in keys[i : i + step])
                for r in self._enrich_rows(spec, cols, quoted):
                    hits.setdefault(str(r[spec["key"]]), []).append({c: r.get(c) for c in cols})
        found: dict[str, dict[str, Any]] = {}
        for key, got in hits.items():
            if spec.get("unique") and len({canonical_json(g) for g in got}) > 1:
                continue  # the key names two different rows there: no tie
            found[key] = got[0]  # first in key order (the query's order)
        empty = dict.fromkeys(cols)
        return [{**r, **found.get(look(r.get(field)), empty)} for r in rows]

    def _arcgis_table(
        self, spec: Mapping[str, Any], cols: list[str]
    ) -> dict[str, list[dict[str, Any]]]:
        """Every (key, columns) row of an enrich layer, read whole once per process, in key
        then column order (as the keyed lookups return them)."""
        layer, key = str(spec["arcgis"]), str(spec["key"])
        where = str(spec.get("where") or "1=1")
        cache = (layer, where, key, *cols)
        table = _ARCGIS_TABLES.get(cache)
        if table is None:
            q = ArcGISQuery(layer, where, (key, *cols), (str(spec.get("order_by", "OBJECTID")),),
                            int(spec.get("page_size", 2000)))  # fmt: skip
            feats, _ = arcgis_fetch_all(self.client, q)

            def order(v: Any) -> tuple[int, float, str]:  # numbers as numbers, blanks last
                if isinstance(v, int | float) and not isinstance(v, bool):
                    return (0, float(v), "")
                return (1, 0.0, str(v)) if v is not None else (2, 0.0, "")

            got = sorted(((str(a.get(key)), {c: a.get(c) for c in cols})
                          for a in (f.get("attributes") or {} for f in feats)
                          if a.get(key) not in (None, "")),
                         key=lambda kv: (kv[0], tuple(order(kv[1][c]) for c in cols)))  # fmt: skip
            table = {}
            for k, v in got:
                table.setdefault(k, []).append(v)
            _ARCGIS_TABLES[cache] = table
        return table

    def _enrich_socrata(
        self, rows: list[dict[str, Any]], spec: Mapping[str, Any]
    ) -> list[dict[str, Any]]:
        """Socrata enrich: all matching rows, each column's distinct values joined with ' | '.
        Up to ENRICH_LOOKUP_MAX keys are looked up with IN queries (fixtures, small windows);
        more read the whole (key, columns) table once per process and keep it."""
        field, key = str(spec["field"]), str(spec["key"])
        cols = [str(c) for c in spec["columns"]]
        keys = sorted({str(r[field]) for r in rows if r.get(field) not in (None, "")})
        portal, dataset = str(spec["socrata"]), str(spec["dataset"])
        only = str(spec.get("where") or "")
        if len(keys) > ENRICH_LOOKUP_MAX:
            table = _SOCRATA_TABLES.get((portal, dataset, only))
            if table is None:
                table = self._socrata_table(portal, dataset, key, cols, only or "1=1")
                _SOCRATA_TABLES[(portal, dataset, only)] = table
        else:
            table = {}
            for i in range(0, len(keys), 100):
                # Column names come from repo config; keys are quoted with '' doubled.
                quoted = ", ".join("'" + k.replace("'", "''") + "'" for k in keys[i : i + 100])
                where = f"{key} IN ({quoted})" + (f" AND ({only})" if only else "")
                part = self._socrata_table(portal, dataset, key, cols, where)
                table.update(part)
        out = []
        for r in rows:
            hits = table.get(str(r.get(field)), [])
            add = {c: " | ".join(sorted({str(h[c]).strip() for h in hits
                                         if str(h.get(c) or "").strip()})) or None
                   for c in cols}  # fmt: skip
            out.append({**r, **add})
        return out

    def _socrata_table(
        self, portal: str, dataset: str, key: str, cols: list[str], where: str
    ) -> dict[str, list[dict[str, Any]]]:
        q = SocrataQuery(portal, dataset, where, (key, ":id"), self.page_size, (key, *cols))
        got, _ = fetch_all(self.client, q)
        table: dict[str, list[dict[str, Any]]] = {}
        for r in got:
            table.setdefault(str(r.get(key)), []).append(r)
        return table

    def _enrich_rows(
        self, spec: Mapping[str, Any], cols: list[str], quoted: str
    ) -> list[dict[str, Any]]:
        if spec.get("arcgis"):
            only = f"({spec['where']}) AND " if spec.get("where") else ""
            data = get_json(self.client, str(spec["arcgis"]) + "/query", {
                "where": f"{only}{spec['key']} IN ({quoted})",
                "outFields": ",".join([str(spec["key"]), *cols]),
                "orderByFields": f"{spec['key']},{cols[0]}",
                "returnGeometry": "false", "f": "json"})  # fmt: skip
            if not isinstance(data, dict) or "error" in data:
                raise LienConfigError(f"{self.source_id}: enrich query failed: {data!r:.200}")
            return [f.get("attributes") or {} for f in data.get("features") or []]
        sql = (
            f"SELECT {spec['key']}, {', '.join(cols)} FROM {spec['table']} "  # noqa: S608
            f"WHERE {spec['key']} IN ({quoted}) ORDER BY {spec['key']}, {cols[0]}"
        )
        resp = self.client.get(str(spec["carto"]), {"q": sql})
        if resp.status != 200:
            raise LienConfigError(f"{self.source_id}: enrich query HTTP {resp.status}")
        rows: list[dict[str, Any]] = json.loads(resp.content).get("rows") or []
        return rows

    def _report_export(self, url: str) -> Response:
        """report_viewer: read the report page, post each step back, then export the rendered
        report from the page's ExportUrlBase (the same session) in the configured format."""
        spec = self.config["report_viewer"]
        today = datetime.now(UTC).date().isoformat()
        page = self.client.get(url)
        for step in spec.get("steps") or ():
            if page.status != 200:
                break
            fields = {
                **form_hidden_fields(page.content.decode("utf-8", "replace")),
                **{str(k): str(v).replace("{today}", today) for k, v in step.items()},
            }
            page = self.client.post_form(url, fields)
        if page.status != 200:
            raise LienConfigError(f"{self.source_id}: HTTP {page.status} from {page.url}")
        m = EXPORT_URL.search(page.content.decode("utf-8", "replace"))
        if m is None:
            raise LienConfigError(f"{self.source_id}: no report export link on {url}")
        base = m.group(1).replace("\\u0026", "&")
        return self.client.get(
            urllib.parse.urljoin(url, base) + str(spec.get("format", "EXCELOPENXML"))
        )

    def _file_rows(self, content: bytes, name: str | None = None) -> list[dict[str, Any]]:
        """Rows of a downloaded workbook, text file or page with Excel and M/D/YYYY dates as
        ISO text, split addresses and the list's as-of date, so normalize reads them like any
        other source."""
        cfg = self.config
        head = int(cfg.get("header_row", 0))
        member = cfg.get("zip_member")
        if member:
            with zipfile.ZipFile(io.BytesIO(content)) as z:
                names = sorted(n for n in z.namelist()
                               if fnmatch.fnmatchcase(n.rsplit("/", 1)[-1].lower(),
                                                      str(member).lower()))  # fmt: skip
                if not names:
                    raise LienConfigError(f"{self.source_id}: {member} not in the zip")
                content = z.read(names[0])
        if self.api == "html":
            tables, banner = html_tables(content)
            if cfg.get("table") == "all":
                table = same_header_tables(tables)
            else:
                idx = int(cfg.get("table", 0))
                table = tables[idx] if idx < len(tables) else []
            blocks = cfg.get("html_blocks")
            if blocks:
                table = html_blocks(content, [str(n) for n in blocks["names"]],
                                    blocks.get("require"), str(blocks.get("tag", "p")))  # fmt: skip
            if cfg.get("html_lines"):
                fixed = cfg["html_lines"]
                table = html_lines(content, [str(n) for n in fixed["names"]], str(fixed["line"]))
            joined = cfg.get("html_tables")
            if joined:
                table = html_joined_tables(tables, [str(n) for n in joined["names"]],
                                           joined.get("require"))  # fmt: skip
            if cfg.get("html_text_rows"):
                table = html_text_rows(content, cfg["html_text_rows"])
            if cfg.get("text_blocks"):
                table = text_blocks(banner, cfg["text_blocks"])
        elif self.api == "pdf":
            if b"%PDF" not in content[:1024]:  # a waiting or error page sent with status 200
                raise LienConfigError(f"{self.source_id}: the download is not a PDF")
            span = (cfg.get("pdf_pages") or {}).get(name)
            pages = range(int(span[0]), int(span[1]) + 1) if span else None
            struck = bool(cfg.get("pdf_drop_struck"))
            with pdf_engine(str(cfg.get("pdf_engine", "builtin")), pages, struck):
                table, banner = self._pdf_table(content, name)
        elif self.api == "csv":
            keep = {str(k): str(v) for k, v in (cfg.get("keep_rows") or {}).items()}
            table, banner = csv_table(content, str(cfg.get("delimiter", ",")),
                                      cfg.get("select") or (), keep), ""  # fmt: skip
            if cfg.get("wide_first"):
                table = join_wide_first(table, str(cfg.get("delimiter", ",")))
            banner = " ".join(c for r in table[:head] for c in r if c)
        elif self.api == "xml":
            table, banner = xml_table(content, str(cfg["xml_row"]), cfg.get("select")), ""
        elif self.api in SEARCH_APIS:
            table, banner = csv_table(content, str(cfg.get("delimiter", ","))), ""
        else:
            tabs = cfg.get("tabs")
            table = (xlsx_tabs(content, tabs) if tabs
                     else xlsx_table(content, int(cfg.get("sheet", 0))))  # fmt: skip
            banner = " ".join(c for r in table[:head] for c in r if c)
        table = table[head:]
        if self.api == "xlsx" and cfg.get("select") and table:
            cols = [i for i, h in enumerate(table[0]) if _header(h) in cfg["select"]]
            table = [[r[i] if i < len(r) else "" for i in cols] for r in table]
        if cfg.get("header_names") and table:
            table = [[str(n) for n in cfg["header_names"]],
                     *table[0 if cfg.get("headerless") else 1:]]  # fmt: skip
        if cfg.get("report_sections"):
            end = next((i for i, r in enumerate(table) if "Year" in r and "Certificates" in r),
                       len(table))  # fmt: skip
            table = table[:end]
        as_of = cfg.get("as_of")
        listed = text_date(banner, str(as_of.get("after", ""))) if as_of else None
        rows: list[dict[str, Any]] = []
        split = cfg.get("address_split")
        above: dict[str, str] = {}
        note = cfg.get("split_note")
        skip = {str(k): re.compile(str(v)) for k, v in (cfg.get("skip_rows") or {}).items()}
        section_field = cfg.get("section_field")
        section = ""
        for row in table_rows(table):
            out: dict[str, Any] = dict(row)
            if section_field:
                cells = [v for v in row.values() if v]
                if len(cells) == 1:
                    section = cells[0]
                    continue
                out[str(section_field)] = section
            fills = cfg.get("fill_down") or ()
            if cfg.get("report_sections") and fills and row.get(fills[0]):
                above = {}  # a new group: a blank cell in it is blank, not the last group's
            for f in fills:
                out[f] = row.get(f) or above.get(f, "")
                above[f] = out[f]
            if note:
                text = str(out.get(note["field"]) or "")
                m = re.search(str(note["pattern"]), text)
                out[note["field"]] = _text(text[: m.start()] + " " + text[m.end() :]) if m else text
                out[note["into"]] = _text(m.group(0).strip(" -*")) if m else None
            if any(rx.search(str(out.get(f) or "")) for f, rx in skip.items()):
                continue
            for name, spec in (cfg.get("regex_fields") or {}).items():
                value = str(out.get(spec["field"]) or "")
                m = re.search(str(spec["pattern"]), value)
                out[name] = m.group(1) if m else value
            for name, spec in (cfg.get("value_codes") or {}).items():
                printed = str(out.get(spec["field"]) or "").strip()
                if printed not in spec["codes"]:
                    raise ValueError(f"{cfg['source_id']}: no {name} code for {printed!r}")
                out[name] = str(spec["codes"][printed])
            for f, co in (cfg.get("couples") or {}).items():
                out[f], out[co] = split_couple(str(out.get(f) or ""))
            for name, spec in (cfg.get("map_fields") or {}).items():
                out[name] = str(spec["values"].get(str(out.get(spec["field"]) or ""), ""))
            for name, f in (cfg.get("ny_sbl_fields") or {}).items():
                out[name] = ny_sbl(str(out.get(f) or ""))
            for f in cfg.get("text_dates") or ():
                out[f] = text_date(str(out.get(f) or ""))
            for f in cfg.get("month_dates") or ():
                month = month_period(str(out.get(f) or ""))
                out[f] = month.isoformat() if month else None
            for f in cfg.get("excel_dates") or ():
                out[f] = excel_date(out.get(f))
            for f in cfg.get("us_dates") or ():
                out[f] = us_date(out.get(f))
            for f in cfg.get("us_short_dates") or ():
                out[f] = us_short_date(out.get(f), datetime.now(UTC).date())
            for name, fields in (cfg.get("first_filled") or {}).items():
                out[name] = next((v for v in (out.get(f) for f in fields) if v), None)
            for name, cols in (cfg.get("whole_names") or {}).items():
                cut, full = str(out.get(cols["cut"]) or ""), str(out.get(cols["full"]) or "")
                more, repeats = str(out.get(cols.get("more")) or ""), full.startswith(cut)
                whole = full if cut and repeats else cut
                if whole and more and (repeats or not full):
                    whole += f" {more}" if re.search(cols["joins"], f"{whole} | {more}") else ""
                out[name] = whole or None
            if split:
                parts = split_address(out.get(split["field"]), str(split.get("form", "comma")))
                for k, v in parts.items():
                    out[f"{split['prefix']}{k}"] = v
            if as_of:
                out[as_of["field"]] = listed
            if cfg.get("positive_amount") and not (self._row_amount(out) or 0) > 0:
                continue  # paid off: listed at 0.00, nothing owed
            wanted = cfg.get("select") if self.api in ("html", "pdf") else None
            rows.append({str(f): out.get(f) for f in wanted} if wanted else out)
        newest = cfg.get("latest_only")
        if newest:
            top = max((str(r.get(newest) or "") for r in rows), default="")
            rows = [r for r in rows if str(r.get(newest) or "") == top]
        return one_per(rows, cfg["one_per"]) if cfg.get("one_per") else rows

    def _grid_pages(
        self, url: str, first: bytes, rows: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Config gridview: `rows` (the first page's) and the rows of every page after it."""
        content, out, before = first, list(rows), rows
        for page in range(2, int(self.config.get("max_pages", 100)) + 2):
            text = content.decode("utf-8", errors="replace")
            if not re.search(rf"Page\${page}\b", html.unescape(text)):
                return out  # the last page has no link to a next one
            fields = {**form_hidden_fields(text), "__EVENTTARGET": str(self.config["gridview"]),
                      "__EVENTARGUMENT": f"Page${page}"}  # fmt: skip
            resp = self.client.post_form(url, fields)
            if resp.status != 200:
                raise LienConfigError(f"{self.source_id}: HTTP {resp.status} from {resp.url}")
            content, new = resp.content, self._file_rows(resp.content)
            if not new or new == before:  # past the last page the grid is empty or repeats
                return out
            out, before = out + new, new
        raise LienConfigError(f"{self.source_id}: more than max_pages pages")

    def _site(self, key: str) -> tuple[str | None, list[str]]:
        """(county name, page urls) of one listing site; with no `sites`, the config url or
        the link_from file."""
        sites = self.config.get("sites") or {}
        if not sites:
            return None, [self.file_url()]
        if key not in sites:
            raise LienConfigError(f"{self.source_id}: no site {key!r}")
        spec = sites[key]
        county = str(spec.get("county") if isinstance(spec, dict) else spec)
        if isinstance(spec, dict) and spec.get("link"):
            return county, [u for _, u in self._site_link(key)]
        urls = spec.get("urls") if isinstance(spec, dict) and spec.get("urls") else None
        templates = urls or self.config.get("site_urls") or [self.config["url"]]
        return county, [str(u).replace("{site}", key) for u in templates]

    def _site_link(self, key: str) -> list[tuple[str, str]]:
        """(the link regex's first group, url) of the document one listing site links on its
        site_page (or its own `page`): the first match, or none; every match when the site has
        `all: true`, but only files on the page's own host, each once. Read once per process."""
        if key not in self._site_links:
            spec = self.config["sites"][key]
            page = str(spec.get("page") or self.config["site_page"]).replace("{site}", key)
            links = self._links_on(page, str(spec["link"]))
            host = urllib.parse.urlsplit(page).netloc  # another site's files are not this county's
            every = {u: (k, u) for k, u in links if urllib.parse.urlsplit(u).netloc == host}
            self._site_links[key] = list(every.values()) if spec.get("all") else links[:1]
        return self._site_links[key]

    def _listing_page(self, url: str, dead_ok: bool = False) -> list[dict[str, Any]]:
        form = self.config.get("post")
        if form is None:
            resp = self.client.get(url)
        else:
            resp = self.client.post_form(url, {str(k): str(v) for k, v in form.items()})
        if resp.status == 404 and self.config.get("missing_page") == "empty":
            return []  # the site posts no list for this county now
        if dead_ok and resp.status in (404, 410):
            return []  # one of many linked documents was taken down
        if resp.status != 200:
            raise LienConfigError(f"{self.source_id}: HTTP {resp.status} from {resp.url}")
        return self._parse_listing(resp.content)

    def _parse_listing(self, content: bytes) -> list[dict[str, Any]]:
        parser = str(self.config["parser"])
        if parser == "json":
            return json_rows(content, self.config.get("rows_key"),
                             self.config.get("key_field"))  # fmt: skip
        if parser not in PARSERS:
            raise LienConfigError(f"{self.source_id}: unknown listing parser {parser!r}")
        return PARSERS[parser](content)

    def _postback_pages(self, url: str, grid: str) -> list[dict[str, Any]]:
        """Every row of an ASP.NET grid (config postback_grid): page 1, then each next page
        while the page read links to it."""
        resp = self.client.get(url)
        rows: list[dict[str, Any]] = []
        for n in range(2, int(self.config.get("max_pages", 100)) + 2):
            if resp.status != 200:
                raise LienConfigError(f"{self.source_id}: HTTP {resp.status} from {url}")
            rows += self._parse_listing(resp.content)
            page = html.unescape(resp.content.decode("utf-8", "replace"))
            if f"__doPostBack('{grid}','Page${n}')" not in page:
                break
            resp = self.client.post_form(url, {**hidden_fields(page), "__EVENTTARGET": grid,
                                               "__EVENTARGUMENT": f"Page${n}"})  # fmt: skip
        return rows

    def listing_rows(self, key: str, limit: int | None = None) -> list[dict[str, Any]]:
        """Every row of one listing site: each of its pages, a '{page}' url page by page, with
        the site's county, the page url, row_key, split addresses and US dates added."""
        county, urls = self._site(key)
        site = (self.config.get("sites") or {}).get(key)
        many = isinstance(site, dict) and bool(site.get("all"))
        rows: list[dict[str, Any]] = []
        spec = self.config.get("options")
        dates = self._option_pages(urls[0], spec) if spec else {}
        for template in dates or urls:
            pages = range(1, int(self.config.get("max_pages", 100)) + 1)
            before: list[dict[str, Any]] | None = None
            for n in pages if "{page}" in template else [0]:
                url = template.replace("{page}", str(n))
                grid = self.config.get("postback_grid")
                got = (
                    self._postback_pages(url, str(grid)) if grid else self._listing_page(url, many)
                )
                if not got or got == before:
                    break
                before = got
                day = {str(spec["into"]): dates[template]} if spec else {}
                rows += [{**r, "listing_url": url, **({"county": county} if county else {}), **day}
                         for r in got]  # fmt: skip
                if limit and len(rows) >= limit:
                    break
            if limit and len(rows) >= limit:
                break
        dated = self.config.get("link_year")
        if dated:
            year = next((k for k, _ in self._site_links.get(key, [])), "")
            jan1 = f"20{year[-2:]}-01-01" if re.fullmatch(r"(?:20)?[0-9]{2}", year) else None
            for r in rows:
                r[dated["into"]] = r.get(dated["field"]) or jan1
                r[dated["year"]] = str(r[dated["into"]] or "")[:4] or None
        look = self.config.get("lookup")
        if look and rows:
            page = self.client.get(str(look["url"]))
            if page.status != 200:
                raise LienConfigError(f"{self.source_id}: HTTP {page.status} from {page.url}")
            table = {
                r[look["key"]]: r[look["value"]] for r in PARSERS[look["parser"]](page.content)
            }
            for r in rows:
                r[look["field"]] = table.get(r.get(look["by"]))
        keys = [str(k) for k in self.config.get("row_key") or ()]
        split = self.config.get("address_split")
        for r in rows:
            if keys:
                parts = [_text(r.get(k)) for k in keys]
                r["row_key"] = "-".join(p for p in parts if p) if all(parts) else None
            if split:
                addr = split_address(r.get(split["field"]), str(split.get("form", "comma")))
                r.update({f"{split['prefix']}{k}": v for k, v in addr.items()})
            for f in self.config.get("us_dates") or ():
                r[f] = us_date(r.get(f))
        skip = {str(k): re.compile(str(v)) for k, v in (self.config.get("skip_rows") or {}).items()}
        rows = [r for r in rows
                if not any(rx.search(str(r.get(f, ""))) for f, rx in skip.items())]  # fmt: skip
        if self.config.get("latest_listing"):
            rows = latest_rows(rows, self.config["latest_listing"])
        return self._enrich(rows[:limit] if limit else rows)

    def _option_pages(self, url: str, spec: Mapping[str, Any]) -> dict[str, str]:
        """{page url: ISO date} for each dated option of the page's drop-down, newest first."""
        resp = self.client.get(url)
        if resp.status != 200:
            raise LienConfigError(f"{self.source_id}: HTTP {resp.status} from {resp.url}")
        found = select_dates(resp.content, str(spec["select"]))
        if not found:
            raise LienConfigError(f"{self.source_id}: no dates in drop-down {spec['select']!r}")
        kept = [x for x in found.items() if x[1] >= str(spec["since"])]
        newest = sorted(kept, key=lambda x: x[1], reverse=True)
        return {str(spec["url"]).replace("{option}", o): day for o, day in newest}

    def fetch(self, request: FetchRequest) -> Fetched:
        limit = request.params.get("limit")
        where = self.where(request.params)
        if self.api == "listing":
            sites = self.config.get("sites") or {"all": None}
            key = str(request.params.get("site") or next(iter(sites)))
            rows_l = self.listing_rows(key, int(limit) if limit else None)
            _county, urls = self._site(key)
            body_l = canonical_json({"site": key, "urls": urls, "rows": rows_l})
            home = (sites.get(key) or {}).get("page") if isinstance(sites.get(key), dict) else None
            page = home or (
                urls[0] if urls else str(self.config["site_page"]).replace("{site}", key)
            )
            return Fetched(self.source_id, page, datetime.now(UTC), 200, body_l,
                           "application/json")  # fmt: skip
        if self.api == "nd_cpt":
            url, cid = str(self.config["url"]), str(self.config["cid"])
            if self._cpt_parcels is None:  # the county's parcel list, read once per process
                self._cpt_parcels = parcel_numbers(self.client, url, cid)
            parts, part = int(self.config["slices"]), int(request.params.get("slice", 0))
            n = len(self._cpt_parcels)
            run = self._cpt_parcels[part * n // parts : (part + 1) * n // parts]
            rows_c = delinquent(self.client, url, cid, run, int(limit) if limit else None)
            body_c = canonical_json({"url": url, "rows": rows_c})
            return Fetched(self.source_id, url, datetime.now(UTC), 200, body_c,
                           "application/json")  # fmt: skip
        if self.api in SEARCH_APIS:
            return self._gsa_export(request.params)
        if self.api in FILE_APIS:
            export = self.config.get("search_export")
            if export:
                url = str(self.config["url"])
                resp = self._search_export(str(request.params.get("file") or export["values"][0]))
            else:
                url = self.file_url(request.params.get("file"))
                resp = (self._report_export(url) if self.config.get("report_viewer")
                        else self.client.get(url))  # fmt: skip
            this_year = str(datetime.now(UTC).year)
            unborn = bool(self.config.get("file_years")) and resp.status == 404 and (
                request.params.get("file") == this_year)  # fmt: skip
            if resp.status != 200 and not unborn:
                raise LienConfigError(f"{self.source_id}: HTTP {resp.status} from {resp.url}")
            files = self.config.get("files")
            name = str(request.params.get("file") or next(iter(files))) if files else None
            rows_x = [] if unborn else self._file_rows(resp.content, name)
            if name is not None:
                rows_x = [{**r, "file": name} for r in rows_x]
            if export and len(rows_x) >= int(export["max_rows"]):
                raise LienConfigError(f"{self.source_id}: {len(rows_x)} rows, the export's "
                                      "limit: split the search further")  # fmt: skip
            if self.config.get("gridview") and not limit:
                rows_x = self._grid_pages(url, resp.content, rows_x)
            rows_x = rows_x[: int(limit)] if limit else rows_x
            dated = self.config.get("url_date")
            if dated:
                as_of = url_date(url, str(dated["pattern"]))
                rows_x = [{**r, str(dated["field"]): as_of} for r in rows_x]
            rows_x = self._enrich(rows_x)
            body_x = canonical_json({"url": url, "rows": rows_x})
            return Fetched(self.source_id, url, resp.retrieved_at, 200, body_x,
                           "application/json")  # fmt: skip
        if self.api == "arcgis":
            q_a = self._arcgis_query(where, int(limit) if limit else 1000,
                                     request.params.get("layer"))  # fmt: skip
            feats, resps = arcgis_fetch_all(self.client, q_a, max_pages=1 if limit else 10_000,
                                            sample=bool(limit))  # fmt: skip
            rows_a = self._enrich([f.get("attributes") or {} for f in feats])
            body_a = canonical_json({"layer": q_a.layer_url, "where": where, "rows": rows_a})
            at_a = resps[-1].retrieved_at if resps else datetime.now(UTC)
            return Fetched(self.source_id, f"{q_a.layer_url}/query?where={where}", at_a, 200,
                           body_a, "application/json")  # fmt: skip
        if self.api == "carto":
            rows_k, at_k = self._carto_rows(where, int(limit) if limit else None)
            body_k = canonical_json({"table": self.config["table"], "where": where,
                                     "rows": rows_k})  # fmt: skip
            return Fetched(self.source_id, f"{self.base_url}&where={where}", at_k, 200, body_k,
                           "application/json")  # fmt: skip
        if self.ckan:
            rows_c, at_c = self._ckan_rows(where, int(limit) if limit else None)
            res = self.config["resource_id"]
            body_c = canonical_json({"resource": res, "where": where, "rows": rows_c})
            return Fetched(self.source_id, f"{self.config['portal']}/datastore/{res}?where={where}",
                           at_c, 200, body_c, "application/json")  # fmt: skip
        q = SocrataQuery(self.config["portal"], self.config["dataset"], where,
                         tuple(self.config.get("order_by", [":id"])),
                         int(limit) if limit else self.page_size,
                         tuple(self.config.get("select") or ()))  # fmt: skip
        rows, responses = fetch_all(self.client, q, max_pages=1 if limit else 10_000,
                                    sample=bool(limit))  # fmt: skip
        rows = self._enrich(rows)
        also = self.config.get("also_datasets") or []
        for spec in also:
            if not spec.get("exclude"):
                rows.extend(self._also_rows(spec, int(limit) if limit else None))
        for spec in also:  # read whole even for a sample: a partial list would let rows through
            if spec.get("exclude"):
                held = {self._uid(self._derive(r)) for r in self._also_rows(spec, None)}
                rows = [r for r in rows if self._uid(self._derive(r)) not in held]
        body = canonical_json(
            {
                "dataset": self.config["dataset"],
                "where": where,
                "rows": rows,
                **({"also": [str(a["dataset"]) for a in also]} if also else {}),
            }
        )
        at = responses[-1].retrieved_at if responses else datetime.now(UTC)
        return Fetched(self.source_id, f"{q.url}?$where={where}", at, 200, body,
                       "application/json")  # fmt: skip

    def _gsa_export(self, params: Mapping[str, str]) -> Fetched:
        """One search of a GSA records, TaxSifter or iTax site, whole: the config's filters
        and, for a year's partition, its first and last day. Only the `select` columns are kept."""
        cfg, limit = self.config, params.get("limit")
        search = {str(k): str(v) for k, v in (cfg.get("search") or {}).items()}
        if cfg.get("date_fields") and "from" in params:
            first, last = (str(f) for f in cfg["date_fields"])
            end = date.fromisoformat(params["to"]) - timedelta(days=1)  # both days are included
            search |= {first: params["from"], last: str(end)}
        if self.api == "taxsifter":
            search = {"from": params["from"], "to": params["to"]}
            end = min(
                date.fromisoformat(params["to"]) - timedelta(days=1), datetime.now(UTC).date()
            )
            found = export_sales(
                self.client, self.base_url, date.fromisoformat(params["from"]), end
            )
        elif self.api == "tn_trustee":
            search = {"entity": str(cfg["entity"]), **params}
            found = export_unpaid(self.client, self.base_url, search)
        elif self.api == "qpaybill":
            search = dict(params)
            found = qpaybill.export_unpaid(self.client, self.base_url, params)
        elif self.api == "wv_sheriff":
            search = dict(params)
            found = wv_sheriff.export_overdue(
                self.client, self.base_url, params, tuple(str(d) for d in cfg["districts"]),
                Decimal(str(cfg.get("detail_from", 0))))  # fmt: skip
        elif self.api == "va_treasurer":
            search = dict(params)
            found = va_treasurer.export_overdue(
                self.client, self.base_url, params, split=bool(cfg.get("split_map")))  # fmt: skip
        elif self.api == "nj_wipp":
            search = dict(params)
            town, collector = str(cfg["town"]), str(cfg["collector"])
            found = nj_wipp.export_debts(self.client, self.base_url, town, params, collector)
        elif self.api == "salt_lake_tax":
            search = dict(params)
            found = salt_lake_tax.export_letter(self.client, self.base_url, params)
        elif self.api == "ut_tax_liens":
            search = dict(params)
            found = ut_tax_liens.export_liens(self.client, self.base_url, params)
        elif self.api == "itax":
            search = dict(params)
            found = export_delinquent(self.client, self.base_url, params)
        elif self.api == "eagle_treasurer":
            search = dict(params)
            found = eagle_treasurer.export_overdue(
                self.client, self.base_url, params, [str(p) for p in cfg["prefixes"]],
                str(cfg["state"]), datetime.now(UTC).date())  # fmt: skip
        else:
            found = export_csv(self.client, self.base_url, str(cfg["export"]), search,
                               pages=cfg.get("read") == "pages")  # fmt: skip
        rows = self._file_rows(found.content) if found.content else []
        keep = [str(f) for f in cfg.get("select") or ()]
        absent = sorted(f for f in keep if rows and f not in rows[0])
        if absent:
            raise LienConfigError(f"{self.source_id}: the export has no column {absent}")
        rows = [{f: r[f] for f in keep} for r in rows] if keep else rows
        rows = rows[: int(limit)] if limit else rows
        hidden = {"hidden": found.hidden} if found.hidden else {}
        body = canonical_json({"url": self.base_url, "search": search, "rows": rows, **hidden})
        return Fetched(self.source_id, self.base_url, datetime.now(UTC), 200, body,
                       "application/json")  # fmt: skip

    def _district_parts(self, district: str) -> list[dict[str, str]]:
        parts = self.config.get("parts") or {}
        return wv_sheriff.district_parts(district, int(parts.get(district, 1)))

    def _also_rows(self, spec: Mapping[str, Any], limit: int | None) -> list[dict[str, Any]]:
        """Config also_datasets: one more dataset of the portal, its rows renamed into this
        config's fields (others dropped) with `const` fields added."""
        where = str(spec.get("where") or "1=1")
        q = SocrataQuery(self.config["portal"], str(spec["dataset"]), where,
                         tuple(spec.get("order_by") or [":id"]), limit or self.page_size,
                         tuple(spec.get("select") or ()))  # fmt: skip
        got, _ = fetch_all(self.client, q, max_pages=1 if limit else 10_000, sample=bool(limit))
        return [rename_row(r, spec) for r in got]

    def _doc_type(self, row: Mapping[str, Any]) -> str:
        """A constant, or {field, map, default}: the row's value looked up in map."""
        spec = self.config["doc_type"]
        if isinstance(spec, str):
            return spec
        value = str(row.get(spec["field"]) or "").strip().upper()
        return str(spec["map"].get(value, spec["default"]))

    def _parcels(self, row: Mapping[str, Any]) -> list[tuple[str | None, str | None]]:
        """Every lot the row names: a pin spec may list several fields (parcels1..parcels15)."""
        spec = self.config.get("parcel") or {}
        if spec.get("kind") == "pin" and isinstance(spec.get("field"), list):
            # With split, each listed field may name several lots (a primary PIN beside an
            # enrich column of additional PINs joined with ' | ').
            values = [row.get(f) for f in spec["field"]]
            if spec.get("split"):
                sep = str(spec["split"])
                values = [p for v in values for p in str(v or "").split(sep)]
            return [self._parcel({**row, "_pin": v}, {**spec, "field": "_pin"})
                    for v in values]  # fmt: skip
        if spec.get("kind") == "pin" and spec.get("split"):
            pins = str(row.get(spec["field"]) or "").split(str(spec["split"]))
            return [self._parcel({**row, "_pin": p}, {**spec, "field": "_pin"}) for p in pins]
        return [self._parcel(row)]

    def _parcel(
        self, row: Mapping[str, Any], spec_over: Mapping[str, Any] | None = None
    ) -> tuple[str | None, str | None]:
        """(parcel_uid, county fips) for the row's lot, or (None, None)."""
        spec = spec_over or self.config.get("parcel") or {}
        if spec.get("kind") == "nyc_bbl":
            b = nyc_bbl(row.get(spec["borough"]), row.get(spec["block"]), row.get(spec["lot"]))
            if b is None:
                return None, None
            county, swis = BOROUGHS[b[0]]
            return f"{county}-{swis}{b}", county
        if spec.get("kind") == "nyc_bbl10":
            raw = str(row.get(spec["field"]) or "").strip().split(".")[0]
            if spec.get("strip"):  # '1-01553-0104' -> '1015530104'
                raw = "".join(ch for ch in raw if ch not in str(spec["strip"]))
            b = nyc_bbl(raw[:1], raw[1:6], raw[6:]) if len(raw) == 10 and raw.isdigit() else None
            if b is None:
                return None, None
            county, swis = BOROUGHS[b[0]]
            return f"{county}-{swis}{b}", county
        if spec.get("kind") == "pin":
            if spec.get("by_county"):  # a statewide list whose counties write ids differently
                spec = {**spec, **(spec["by_county"].get(str(self._county(row))) or {})}
            pin = _text(row.get(spec["field"]))
            if pin and spec.get("strip"):  # e.g. '-': '9608-10-8745-00000' -> '960810874500000'
                pin = "".join(ch for ch in pin if ch not in str(spec["strip"])) or None
            if pin and spec.get("zfill"):  # a folio read as a number lost its leading zero
                pin = pin.zfill(int(spec["zfill"]))
            if pin and spec.get("match") and not re.fullmatch(str(spec["match"]), pin):
                return None, None  # another numbering in the same field: names no lot here
            if pin and spec.get("lstrip_zeros"):
                pin = pin.lstrip("0") or None
            if pin and spec.get("suffix"):  # a PIN the owner layer keys with a suffix ('-000')
                pin = pin + str(spec["suffix"])
            rules = spec.get("rewrite") or []  # {pattern, replace}, or a list: re.sub, once each
            for rw in [rules] if isinstance(rules, Mapping) else rules:
                if pin:
                    pin = re.sub(str(rw["pattern"]), str(rw["replace"]), pin, count=1) or None
            if pin and spec.get("prefix"):  # {field, map}: a code looked up from a column
                pre = spec["prefix"]
                code = pre["map"].get(_text(row.get(pre["field"])) or "")
                if code is None:
                    return None, None  # without its municipality the number names no lot
                pin = str(code) + pin
            if pin is None or not pin.strip("0-. "):  # blank or a zeros placeholder
                return None, None
            # A statewide list names each row's county instead (county_name_field).
            county = spec.get("county_fips") or self._county(row)
            if not re.fullmatch(r"\d{5}", str(county)):
                return None, None
            return f"{county}-{norm_parcel_id(pin)}", str(county)
        return None, None

    def _county(self, row: Mapping[str, Any]) -> str:
        spec = self.config.get("parcel") or {}
        if spec.get("kind") == "nyc_bbl":
            hit = BOROUGHS.get(str(row.get(spec["borough"]) or "").strip().upper())
            if hit:
                return hit[0]
        if spec.get("kind") == "nyc_bbl10":
            hit = BOROUGHS.get(str(row.get(spec["field"]) or "")[:1])
            if hit:
                return hit[0]
        layer = self.config.get("county_from")
        if layer:
            cfg = parcel_config(str(layer))
            try:
                return county_from_spec(cfg.state, cfg.county_spec(0), row).fips5
            except KeyError:
                pass  # no county field or an unmapped code: no county, so no lot
        field = self.config.get("county_name_field")
        if field:
            name = str(row.get(field) or "").strip()
            alias = {k.upper(): v for k, v in (self.config.get("county_aliases") or {}).items()}
            name = alias.get(name.upper(), name)
            fips = _county_by_name(self.config["state"]).get(norm_county_name(name))
            if fips:
                return fips
        return str(self.config.get("county_fips") or self.config["state"])

    def _uid(self, row: Mapping[str, Any]) -> str | None:
        spec = self.config["uid"]
        if isinstance(spec, list):
            parts = [_text(row.get(f)) for f in spec]
            return None if not any(parts) else "-".join(p or "" for p in parts)
        return _join(row, spec)

    def _possible_date(self, day: date, retrieved: date) -> bool:
        """Whether the source can have meant this date. A lien list may date its rows ahead (an
        auction, a hearing), so every date stands here; deeds.py is stricter."""
        return True

    def _raw_rows(self, fetched: Fetched) -> Iterator[Mapping[str, Any]]:
        yield from json.loads(fetched.content).get("rows") or []

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        """Rows sharing a uid are one lien: status versions (NY warrants), one row per debtor
        (CT), or one per docket entry or lot (foreclosures, evictions). They are merged: all
        parties and lots, the first amount and doc type in content order, any release date."""
        cfg = self.config
        groups: dict[str, list[Mapping[str, Any]]] = {}
        amend = cfg.get("amendments")
        amended: dict[str, list[Mapping[str, Any]]] = {}
        first_day = _date(str(cfg.get("first_day") or ""))
        data = json.loads(fetched.content)
        if data.get("hidden"):  # results the source counted and did not list (gsa_export)
            gap = {"search": data["search"], "not_listed": data["hidden"]}
            ctx = RecordContext(fetched, self._county({}), f"search-{stable_id(str(gap))}",
                                "search", gap)  # fmt: skip
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="search_rows_missing",
                           target_table="instrument", detail=gap)  # fmt: skip
        for raw in self._raw_rows(fetched):
            row = self._derive(raw)
            if cfg.get("listed_on"):  # a current list with no per-row date: the fetch date
                listed = cfg.get("list_date") or fetched.retrieved_at.date()
                row = {**row, cfg["listed_on"]: str(listed)}
            due = _date(row.get(cfg["date_field"]))
            if amend and self._is_amendment(row):
                number = _text(row.get(amend["uid"]))
                if number and due is not None:
                    amended.setdefault(number, []).append(row)
                continue
            uid_raw = self._uid(row)
            grace = cfg.get("past_due_days")
            if (
                grace is not None
                and due is not None
                and (due > fetched.retrieved_at.date() - timedelta(days=int(grace)))
            ):
                continue  # a current bill, not yet delinquent: a balance, not a debt
            if due is not None and not self._possible_date(due, fetched.retrieved_at.date()):
                continue
            if first_day and due is not None and due < first_day:
                continue
            if uid_raw and due is not None:
                groups.setdefault(uid_raw, []).append(row)  # no key or no date: skipped
        for uid_raw in sorted(groups):
            rows = sorted(groups[uid_raw], key=canonical_json)
            if cfg.get("latest_by"):
                rows.sort(key=lambda r: _amount(r.get(cfg["latest_by"])) or 0, reverse=True)
            if cfg.get("latest_first"):  # the row of the latest date leads (stable sort)
                rows.sort(key=lambda r: _date(r.get(cfg["latest_first"])) or date.min,
                          reverse=True)  # fmt: skip
            first = rows[0]
            recorded = min(d for d in (_date(r.get(cfg["date_field"])) for r in rows) if d)
            lots = sorted({lot for r in rows for lot in self._parcels(r) if lot[0]})
            county = lots[0][1] if lots else None
            ctx = RecordContext(fetched, county or self._county(first), uid_raw, "lien",
                                rows[0] if len(rows) == 1 else {"rows": rows})  # fmt: skip
            uid = stable_id(self.source_id, "lien", uid_raw)
            doc_raw = self._doc_type_raw(first)
            amounts = [a for a in (self._row_amount(r) for r in rows) if a is not None]
            amount = amounts[0] if amounts else None
            flag = cfg.get("satisfied_flag")
            done = tuple(v.lower() for v in cfg.get("satisfied_values") or SATISFIED)
            if self.source_id in debt_status.sources():  # the printed status words decide
                doc_raw += debt_status.mark(
                    debt_status.status_of(self.source_id, rows, amount).status)  # fmt: skip
            elif (
                flag
                and any(str(r.get(flag)).strip().lower() in done for r in rows)
                and not (cfg.get("satisfied_needs_no_balance") and amount)
            ):
                doc_raw += " (satisfied)"  # no satisfaction date is published: marked only
            elif ended := cfg.get("ended_match"):
                notes = [str(r.get(ended["field"]) or "") for r in rows]
                for pattern, status in ended["status"].items():
                    if any(re.search(str(pattern), n) for n in notes):
                        doc_raw += debt_status.mark(str(status))
                        break
            if amount == 0 and cfg.get("zero_amount_is_blank"):
                amount = None  # 0.00 printed for 'no judgment yet', not a judgment of $0
            lapse_field = cfg.get("lapse_date")
            lapses = [d for d in (_date(r.get(lapse_field)) for r in rows) if d is not None
                      ] if lapse_field else []  # fmt: skip
            lapse = max(lapses) if lapses else None  # a later list's date when they differ
            if lapse is not None and lapse.year >= 9999:
                lapse = None
            price_field = cfg.get("consideration")
            price = _amount(first.get(price_field)) if price_field else None
            # Over 14 digits is another field's value typed into the price (a parcel number).
            if price is not None and not 0 < price < 10**12:
                price = None
            book_field, page_field = cfg.get("book_page") or (cfg.get("book"), cfg.get("page"))
            book, page = _book_page(first, book_field, page_field)
            number_field = cfg.get("instrument_number") or cfg.get("number")
            number = _text(first.get(number_field)) if number_field else None
            number_match = cfg.get("instrument_number_match")
            if number and number_match and not re.fullmatch(str(number_match), number):
                number = None
            if number and number_field in _fields(book_field):
                book = page = None
            book_type = _text(cfg.get("book_type")) if book else None
            premises, premises_row = self._property(first)
            yield ctx.source_record()
            if premises_row is not None:
                yield NormalizedRow("address", premises_row)
            yield ctx.fact(
                "instrument", instrument_uid=uid, instrument_number=number or uid_raw,
                book_type=book_type, book=book, page=page, doc_type_raw=doc_raw,
                doc_type=self._doc_type(first),
                recorded_on=recorded, recorded_seq=None, executed_on=None, consideration=price,
                principal_amount=amount, max_secured_amount=None, maturity_date=lapse,
                amount_source="index" if amount is not None or price is not None else None,
                legal_desc_raw=premises,
            )  # fmt: skip
            for parcel_uid, _county in lots:
                yield ctx.fact("instrument_parcel", instrument_uid=uid, parcel_uid=parcel_uid,
                               method="index_parcel_id",
                               evidence={"source_fields": cfg["parcel"],
                                         **self._link_evidence(rows, parcel_uid)})  # fmt: skip
            yield from self._facts(ctx, uid, rows)
            if cfg.get("tax_sale_events"):
                read_on = fetched.retrieved_at.date()
                listed = _date(str(cfg.get("list_date") or "")) or read_on
                yield from tax_sale_events.events(
                    ctx, cfg["tax_sale_events"], rows, [p for p, _c in lots if p], listed,
                    read_on, _date, _amount)  # fmt: skip
            yield from self._parties(ctx, uid, rows)
            surplus = cfg.get("surplus")
            if surplus is not None:
                bid_field = surplus.get("winning_bid")
                bid = _amount(first.get(bid_field)) if bid_field else None
                left = amount if amount is not None and amount >= 0 else None
                held_field = surplus.get("held_on")
                held_on = _date(first.get(held_field)) if held_field else None
                # paid out in full: the list prints a payment and nothing left over
                paid_field = surplus.get("paid")
                paid = _amount(first.get(paid_field)) if paid_field else None
                paid_out = bool(paid and paid > 0 and not left)
                yield ctx.fact(
                    "forced_sale", sale_uid=uid, sale_type=surplus["sale_type"],
                    parcel_uid=lots[0][0] if lots else None, case_uid=None,
                    foreclosed_uid=None, foreclosing_party_id=None, status="held",
                    scheduled_on=None, held_on=held_on, opening_bid=None, opening_bid_basis=None,
                    winning_bid=bid if bid is not None and bid > 0 else None, credit_bid=None,
                    buyer_party_id=None, redemption_deadline=None,
                    surplus_amount=Decimal(0) if paid_out else left,
                    surplus_holder=surplus["holder"],
                    surplus_status="paid" if paid_out else "held",
                    surplus_claim_deadline=None, deadline_basis=None,
                )  # fmt: skip
            if cfg.get("forced_sale") is not None:
                yield self._forced_sale(ctx, uid, rows, lots[0][0] if lots else None)
            rel_field = cfg.get("released_on")
            rel_dates = [d for d in (_date(r.get(rel_field)) for r in rows)
                         if d is not None and d >= recorded] if rel_field else []  # fmt: skip
            if rel_dates:
                rel_uid = stable_id(self.source_id, "release", uid_raw)
                yield ctx.fact(
                    "instrument", instrument_uid=rel_uid, instrument_number=f"{uid_raw}-SAT",
                    book_type=None, book=None, page=None, doc_type_raw=f"{doc_raw} satisfied",
                    doc_type="RELEASE", recorded_on=min(rel_dates), recorded_seq=None,
                    executed_on=None, consideration=None, principal_amount=None,
                    max_secured_amount=None, maturity_date=None, amount_source=None,
                    legal_desc_raw=None,
                )  # fmt: skip
                yield ctx.fact("instrument_ref", from_uid=rel_uid, to_uid=uid,
                               ref_type="releases", scope_parcel_uid=None,
                               method="index_xref")  # fmt: skip
            yield from self._closings(ctx, uid, uid_raw, rows, recorded, doc_raw,
                                      fetched.retrieved_at.date())  # fmt: skip
        for number in sorted(amended):
            yield from self._amendment(fetched, number, amended[number])

    def _closings(self, ctx: RecordContext, uid: str, uid_raw: str,
                  rows: list[Mapping[str, Any]], recorded: date, doc_raw: str,
                  today: date) -> Iterator[NormalizedRow]:  # fmt: skip
        """Config closed_on: each closing date the source prints, as a release that keeps its
        reason (module docstring)."""
        for spec in self.config.get("closed_on") or []:
            reason = str(spec["reason"])
            days = [d for d in (_date(r.get(spec["field"])) for r in rows)
                    if d is not None and recorded <= d <= today]  # fmt: skip
            if not days:
                continue
            rel_uid = stable_id(self.source_id, reason, uid_raw)
            yield ctx.fact(
                "instrument", instrument_uid=rel_uid,
                instrument_number=f"{uid_raw}-{reason.upper()}", book_type=None, book=None,
                page=None, doc_type_raw=f"{doc_raw} {reason}", doc_type="RELEASE",
                recorded_on=min(days), recorded_seq=None, executed_on=None, consideration=None,
                principal_amount=None, max_secured_amount=None, maturity_date=None,
                amount_source=None, legal_desc_raw=None,
            )  # fmt: skip
            yield ctx.fact("instrument_ref", from_uid=rel_uid, to_uid=uid, ref_type="releases",
                           scope_parcel_uid=None, method="index_xref")  # fmt: skip

    def _link_evidence(
        self, rows: list[Mapping[str, Any]], parcel_uid: str | None
    ) -> dict[str, Any]:
        """Config parcel.evidence: those fields of the first row that names the lot."""
        fields = (self.config.get("parcel") or {}).get("evidence")
        if not fields:
            return {}
        row = next(r for r in rows if any(p == parcel_uid for p, _c in self._parcels(r)))
        return {"row": {f: _text(row.get(f)) for f in fields if _text(row.get(f))}}

    def _forced_sale(
        self, ctx: RecordContext, uid: str, rows: list[Mapping[str, Any]], lot: str | None
    ) -> NormalizedRow:
        """Config forced_sale: the sale the list sets, as the list prints it (module
        docstring)."""
        spec = self.config["forced_sale"]
        dates = [d for d in (_date(r.get(spec["date"])) for r in rows) if d is not None]
        if spec["status"].get("latest") and dates:  # each sale day has its own row
            rows = [r for r in rows if _date(r.get(spec["date"])) == max(dates)]
        found = {self._sale_status(r) for r in rows}
        kind = spec["sale_type"]
        if isinstance(kind, dict):
            kind = _text(rows[0].get(kind["field"])) or kind["default"]
        return ctx.fact(
            "forced_sale", sale_uid=uid, sale_type=kind, parcel_uid=lot,
            case_uid=None, foreclosed_uid=uid, foreclosing_party_id=None,
            status=found.pop() if len(found) == 1 else "unknown",
            scheduled_on=max(dates) if dates else None, held_on=None, opening_bid=None,
            opening_bid_basis=None, winning_bid=None, credit_bid=None, buyer_party_id=None,
            redemption_deadline=None, surplus_amount=None, surplus_holder=None,
            surplus_status=None, surplus_claim_deadline=None, deadline_basis=None,
        )  # fmt: skip

    def _sale_status(self, row: Mapping[str, Any]) -> str:
        """The status a row's printed text maps to (config forced_sale.status)."""
        spec = self.config["forced_sale"]["status"]
        text = _text(row.get(spec["field"])) if spec.get("field") else None
        if not text:
            return str(spec["default"])
        for pattern, status in (spec.get("map") or {}).items():
            if re.search(str(pattern), text, re.IGNORECASE):
                return str(status)
        return str(spec.get("unmatched", spec["default"]))

    def _is_amendment(self, row: Mapping[str, Any]) -> bool:
        """Config amendments: the row's filing type is not one of the original types."""
        spec = self.config["amendments"]
        originals = {str(v).strip().upper() for v in spec["originals"]}
        return str(row.get(spec["field"]) or "").strip().upper() not in originals

    def _amendment(
        self, fetched: Fetched, number: str, group: list[Mapping[str, Any]]
    ) -> Iterator[NormalizedRow]:
        """One filing on earlier filings (config amendments): an instrument with the filing
        type as printed, a ref to each filing it names, and the parties of `roles`."""
        spec = self.config["amendments"]
        rows = sorted(group, key=canonical_json)
        first = rows[0]
        kind = _text(first.get(spec["field"])) or ""
        mapping = {str(k).strip().upper(): v for k, v in (spec.get("map") or {}).items()}
        doc_type, ref_type = mapping.get(kind.upper()) or spec.get("default") or AMENDMENT_DEFAULT
        recorded = min(d for d in (_date(r.get(self.config["date_field"])) for r in rows) if d)
        ctx = RecordContext(fetched, self._county(first), number, "amendment",
                            rows[0] if len(rows) == 1 else {"rows": rows})  # fmt: skip
        uid = stable_id(self.source_id, "amendment", number)
        yield ctx.source_record()
        yield ctx.fact(
            "instrument", instrument_uid=uid, instrument_number=number, book_type=None,
            book=None, page=None, doc_type_raw=kind or doc_type, doc_type=doc_type,
            recorded_on=recorded, recorded_seq=None, executed_on=None, consideration=None,
            principal_amount=None, max_secured_amount=None, maturity_date=None,
            amount_source=None, legal_desc_raw=None,
        )  # fmt: skip
        originals = sorted({o for o in (_text(r.get(spec["original"])) for r in rows) if o})
        filed_on = [stable_id(self.source_id, "lien", o) for o in originals]
        yield from amendment_refs(ctx, uid, filed_on, ref_type)
        roles = {str(r) for r in spec.get("roles") or ["creditor"]}
        yield from self._parties(ctx, uid, rows, roles)

    def _doc_type_raw(self, row: Mapping[str, Any]) -> str:
        """The configured label: a constant, a field's value, or a label followed by the
        flag fields the row marks true; the doc type when that is blank."""
        spec = self.config["doc_type_raw"]
        if isinstance(spec, dict) and "flags" in spec:
            on = [str(f) for f in spec["flags"]
                  if str(row.get(f)).strip().lower() in SATISFIED]  # fmt: skip
            label = str(spec.get("label") or "")
            return f"{label}: {', '.join(on)}" if on else label or self._doc_type(row)
        if isinstance(spec, dict):
            filled = (_text(row.get(f)) for f in _fields(spec["field"]))
            return next((t for t in filled if t), None) or self._doc_type(row)
        return str(spec) or self._doc_type(row)

    def _property(self, row: Mapping[str, Any]) -> tuple[str | None, dict[str, Any] | None]:
        """(text as printed, normalized address row) of config property_address, or Nones."""
        spec = self.config.get("property_address")
        if not spec:
            return None, None
        line1 = _join(row, spec.get("line1"))
        city = _text(row.get(spec["city"])) if spec.get("city") else _text(spec.get("city_const"))
        state = (_text(row.get(spec["state"])) if spec.get("state")
                 else _text(spec.get("state_const")))  # fmt: skip
        zipc = _text(row.get(spec["zip"])) if spec.get("zip") else None
        zip5 = zipc[:5] if zipc and re.fullmatch(r"[0-9]{5}", zipc[:5]) else None
        text = ", ".join(p for p in (line1, city, " ".join(x for x in (state, zip5) if x)) if p)
        if not line1:
            return None, None  # no street: nothing names the property
        if spec.get("address_row", True) is False:
            return text, None
        return text, normalized_address(line1, city, state, zip5)

    def _facts(
        self, ctx: RecordContext, uid: str, rows: list[Mapping[str, Any]]
    ) -> Iterator[NormalizedRow]:
        """instrument_fact rows for config `facts`, from the first row that fills each field."""
        for fact, spec in sorted((self.config.get("facts") or {}).items()):
            field = spec["field"] if isinstance(spec, dict) else spec
            omit = (spec.get("omit") or []) if isinstance(spec, dict) else []
            for r in rows:
                if fact in FACT_NUMBER:
                    num = _amount(r.get(field)) if _text(r.get(field)) else None
                    if num is None:
                        continue
                    if any(_amount(o) == num for o in omit):
                        break
                    value: dict[str, Any] = {"value_num": num, "value_text": None}
                elif fact in FACT_DATE:
                    when = _date(r.get(field))
                    if when is None:
                        continue
                    value = {"value_num": None, "value_text": None, "value_date": when}
                else:
                    text = _text(r.get(field))
                    if text is None:
                        continue
                    if text.casefold() in {str(o).casefold() for o in omit}:
                        break
                    value = {"value_num": None, "value_text": text}
                yield ctx.fact("instrument_fact", instrument_uid=uid, fact=fact,
                               source_field=field, **{"value_date": None, **value})  # fmt: skip
                break

    def _derive(self, row: Mapping[str, Any]) -> Mapping[str, Any]:
        """Fields computed from the raw row: a case caption 'A vs B' split into
        caption_plaintiff and caption_defendant (config caption_field)."""
        split = self.config.get("address_split")
        if split and self.api not in (*FILE_APIS, "listing"):  # split at fetch
            addr = split_address(row.get(split["field"]), str(split.get("form", "comma")))
            row = {**row, **{f"{split['prefix']}{k}": v for k, v in addr.items()}}
        keys = self.config.get("ny_sbl_fields") or {}
        if keys and self.api not in FILE_APIS:  # file rows: done at fetch
            dec = bool(self.config.get("ny_sbl_decimal"))
            row = {**row, **{n: ny_sbl(str(row.get(f) or ""), dec) for n, f in keys.items()}}
        joins = self.config.get("join_fields") or {}
        if joins:
            row = dict(row)
            for name, spec in joins.items():
                parts = [p for p in (_text(row.get(f)) for f in spec["fields"]) if p]
                optional = spec.get("optional") or ()
                full = all(_text(row.get(f)) for f in spec["fields"] if f not in optional)
                joined = str(spec.get("prefix", "")) + str(spec.get("sep", "")).join(parts)
                row[name] = joined if full else None
        for name, (total, less) in (self.config.get("difference_fields") or {}).items():
            a, b = _amount(row.get(total)), _amount(row.get(less))
            row = {**row, name: None if a is None or b is None else str(a - b)}
        years = self.config.get("year_dates") or ()
        if years:
            row = dict(row)
            for f in years:
                y = str(row.get(f) or "").strip()[:4]
                row[f] = f"{y}-01-01" if y.isdigit() and len(y) == 4 else None
        for name, f in (self.config.get("date_years") or {}).items():
            day = _date(row.get(f))
            row = {**row, name: str(day.year) if day else None}
        for f, year in (self.config.get("serial_dates") or {}).items():
            iso = excel_date(row.get(f)) or ""
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", iso):
                y = str(row.get(year) or "").strip()[:4]
                iso = f"{y}-01-01" if y.isdigit() and len(y) == 4 else ""
            row = {**row, f: iso or None}
        for f in self.config.get("number_dates") or ():
            n = str(row.get(f) or "").strip()
            row = {**row, f: f"{n[:4]}-{n[4:6]}-{n[6:]}" if n.isdigit() and len(n) == 8 else None}
        for f in self.config.get("year_end_dates") or ():
            y = str(row.get(f) or "").strip()[:4]
            row = {**row, f: f"{y}-12-31" if y.isdigit() and len(y) == 4 else None}
        field = self.config.get("caption_field")
        if not field:
            return row
        parts = CAPTION_VS.split(str(row.get(field) or ""), maxsplit=1)
        if len(parts) != 2:
            return row
        return {**row, "caption_plaintiff": _text(parts[0]), "caption_defendant": _text(parts[1])}

    def _pdf_table(self, content: bytes, name: str | None = None) -> tuple[list[list[str]], str]:
        """The PDF's table (by the config's pdf_fields, pdf_blocks, pdf_costs, pdf_centered,
        pdf_columns or header) and its whole text, read with the config's pdf_engine."""
        cfg = self.config
        cols = cfg.get("pdf_columns")
        if cfg.get("pdf_fields"):
            table = pdf_field_rows(content, cfg["pdf_fields"])
        elif cfg.get("pdf_blocks"):
            table = pdf_block_rows(content, cfg["pdf_blocks"])
        elif cfg.get("pdf_costs"):
            table = pdf_cost_rows(content, cfg["pdf_costs"], name)
        elif cfg.get("pdf_centered"):
            table = centered_rows(content, cfg["pdf_centered"])
        elif cols:
            names = [str(n) for n in cols["names"]]
            cuts, require = cols["cuts"], cols.get("require")
            if isinstance(cuts, dict):
                cuts = cuts[name]
            if require and all(isinstance(v, dict) for v in require.values()):
                require = require[name]
            edges = [float(c) for c in cuts]
            panels: list[tuple[float, float] | None] = [
                (float(x0), float(x1)) for x0, x1 in cols.get("panels") or []
            ]
            found = [r for panel in (panels or [None]) for r in
                     pdf_rows(content, names, edges, str(cfg["header"]),
                              require=require, panel=panel,
                               wrap_around=cols.get("wrap_around"),
                               gap=float(cols.get("gap", 1.0)))]  # fmt: skip
            table = [names, *([r[n] for n in names] for r in found)]
        else:
            table = pdf_table(content, str(cfg["header"]))
        return table, pdf_text(content)

    def _row_amount(self, row: Mapping[str, Any]) -> Decimal | None:
        """The row's amount field, or the sum of a list of fields (None if all are blank)."""
        read = _amount_in_text if self.config.get("amount_in_text") else _amount
        found = [a for a in (read(row.get(f)) for f in _fields(self.config.get("amount")))
                 if a is not None]  # fmt: skip
        return sum(found, Decimal(0)).quantize(Decimal("0.01")) if found else None

    def _parties(
        self,
        ctx: RecordContext,
        uid: str,
        rows: list[Mapping[str, Any]],
        roles: set[str] | None = None,
    ) -> Iterator[NormalizedRow]:
        """The config's parties on these rows (only those of `roles` when given)."""
        skip = {s.upper() for s in self.config.get("skip_names", [])}
        found: dict[str, dict[str, dict[str, Any] | None]] = {}
        for row in rows:
            for p in self.config["parties"]:
                if not _party_applies(p, row) or (roles is not None and p["role"] not in roles):
                    continue
                cuts = p.get("cut_at") or []  # 'DOE LLC, 1 MAIN ST, CANTON OH' -> 'DOE LLC'
                cuts = [str(c) for c in (cuts if isinstance(cuts, list) else [cuts])]
                join = _join_lines if "\n" in cuts else _join  # _join squeezes the line breaks out
                raw = _text(p["const"]) if "const" in p else join(row, p.get("name"))
                spec = p.get("split")
                seps = [s for s in (str(x).strip() for x in (
                    spec if isinstance(spec, list) else [spec or ""])) if s]  # fmt: skip
                splitter = "|".join(SLASH if s == "/" else re.escape(s) for s in seps)
                names = [n.strip() for n in re.split(splitter, raw)] if raw and seps else [raw]
                if p.get("comma_list") and raw:  # 'DOE\\, JANE,ROE\\, JOHN'
                    names = [" ".join(n.replace("\\,", ",").split())
                             for n in re.split(r"(?<!\\),", raw)]  # fmt: skip
                if p.get("split_people") and raw:
                    names = list(split_people(raw))
                if p.get("strip"):  # quote marks around each name: '"DOE, JANE"'
                    names = [n.strip(str(p["strip"])).strip() if n else n for n in names]
                for cut in cuts:
                    names = [n.split(cut, 1)[0].strip() if n else n for n in names]
                if p.get("skip_match"):  # 'PARISH ADJUDICATION 2012' among the owners
                    names = [n for n in names if not (n and re.search(str(p["skip_match"]), n))]
                a = p.get("address") or {}
                zipc = _text(row.get(a["zip"])) if a.get("zip") else None
                zip5 = zipc[:5] if zipc and re.fullmatch(r"[0-9]{5}", zipc[:5]) else None
                state = (_text(row.get(a["state"])) if a.get("state") and a["state"] in row
                         else _text(a.get("state_const")))  # fmt: skip
                city = (_text(row.get(a["city"])) if a.get("city")
                        else _text(a.get("city_const")))  # fmt: skip
                street, tail = (
                    _join(row, a.get("line1")),
                    row.get(a["csz"]) if a.get("csz") else None,
                )
                if a.get("lines"):
                    street, tail = mail_lines([row.get(f) for f in a["lines"]])
                if tail:  # one field holding "CITY ST 12345" or "City, ST 12345"
                    text = tail
                    form = "city_state_zip" if "," in str(text or "") else "city_st_zip"
                    csz = split_address(text, form)
                    city = city or csz["city"]
                    state = state or csz["state"]
                    zip5 = zip5 or csz["zip"]
                addr = normalized_address(street, city, state, zip5) if a else None
                role = (p.get("role_by_type") or {}).get(self._doc_type(row), p["role"])
                by_name = found.setdefault(role, {})
                for name in names:
                    if not name or name.upper() in skip:
                        continue
                    if name not in by_name or (by_name[name] is None and addr is not None):
                        by_name[name] = addr
        for role in sorted(found):
            for seq, name in enumerate(sorted(found[role]), start=1):
                addr = found[role][name]
                if addr is not None:
                    yield NormalizedRow("address", addr)
                nc = classify(name)
                party_id = stable_id(self.source_id, ctx.record_key, role, str(seq), clean(name))
                yield ctx.fact("party", party_id=party_id, raw_name=name,
                               party_kind=nc.party_kind, org_form=nc.org_form,
                               org_name_norm=nc.org_name_norm,
                               address_id=None if addr is None else addr["address_id"])  # fmt: skip
                yield ctx.fact("instrument_party", instrument_uid=uid, party_id=party_id,
                               role=role, seq=seq)  # fmt: skip

    def health(self) -> HealthReport:
        """Up or not, with the field names (shape) and, where the API counts, the row count:
        equity.health_history compares both with the previous day."""
        now = datetime.now(UTC)
        if self.held:  # not read until the owner rules on the site's terms
            return HealthReport(self.source_id, False, now, "held: terms_approved not set")
        if self.api == "arcgis":  # the row count over every layer, filtered like the fetch
            # (one layer per year: an old year's layer can empty out once its bills are paid)
            layers = [str(u) for u in self.config.get("layer_urls") or [self.config["layer_url"]]]
            n = 0
            for layer in layers:
                body = get_json(self.client, layer + "/query",
                                {"where": self.config.get("where") or "1=1",
                                 "returnCountOnly": "true", "f": "json"})  # fmt: skip
                n += int(body.get("count") or 0)
            meta = get_json(self.client, layers[-1], {"f": "json"})  # newest layer's fields
            fields = tuple(sorted(str(f["name"]) for f in meta.get("fields") or []))
            return HealthReport(self.source_id, n > 0, now, f"{n} rows", fields, n)
        if self.api == "nd_cpt":  # up when the county's parcels are listed
            n_c = len(parcel_numbers(self.client, str(self.config["url"]), str(self.config["cid"])))
            return HealthReport(self.source_id, n_c > 0, now, f"{n_c} parcels")
        if self.api == "listing":  # the first site listing a sale (a county can list none)
            for key in list(self.config.get("sites") or {"all": None})[:3]:
                rows_s = self.listing_rows(str(key), 1)
                if rows_s:
                    return HealthReport(self.source_id, True, now, "ok", tuple(sorted(rows_s[0])))
            return HealthReport(self.source_id, False, now, "no rows")
        if self.api in FILE_APIS:
            rows_f = json.loads(self.fetch(FetchRequest({"limit": "1"})).content)["rows"]
            return HealthReport(self.source_id, bool(rows_f), now, "ok" if rows_f else "no rows",
                                tuple(sorted(rows_f[0])) if rows_f else ())  # fmt: skip
        if self.ckan or self.api == "carto":
            rows_h = (self._carto_rows("1=1", 1) if self.api == "carto"
                      else self._ckan_rows("1=1", 1))[0]  # fmt: skip
            shape = tuple(sorted(k for k in rows_h[0] if not k.startswith("_"))) if rows_h else ()
            return HealthReport(self.source_id, bool(rows_h), now,
                                "ok" if rows_h else "no rows", shape)  # fmt: skip
        portal, dataset = self.config["portal"], self.config["dataset"]
        where = self.where({})
        q = SocrataQuery(portal, dataset, where,
                         tuple(self.config.get("order_by", [":id"])), 1)  # fmt: skip
        rows, _ = fetch_all(self.client, q, max_pages=1, sample=True)
        return HealthReport(self.source_id, bool(rows), now, "ok" if rows else "no rows",
                            *self._socrata_shape_and_count(q))  # fmt: skip

    def _socrata_shape_and_count(self, q: SocrataQuery) -> tuple[tuple[str, ...], int | None]:
        """Socrata drops null fields from rows, so the shape comes from the dataset's columns.
        A failed metadata or count call leaves them unknown; it does not mark the source down."""
        try:
            view = json.loads(self.client.get(f"{q.portal}/api/views/{q.dataset}.json").content)
            shape = tuple(sorted(str(c["fieldName"]) for c in view.get("columns") or []
                                 if not str(c["fieldName"]).startswith(":")))  # fmt: skip
            params = {"$select": "count(*) AS n", **({"$where": q.where} if q.where else {})}
            counted = json.loads(self.client.get(q.url, params).content)
            n = int(counted[0]["n"]) if isinstance(counted, list) and counted else None
        except (ValueError, KeyError, TypeError, AttributeError):
            return (), None
        return shape, n


def lien_adapter_for(cfg: LienConfig) -> type[LienAdapter]:
    sid = cfg["source_id"]
    return type("Liens_" + sid.replace(".", "_"), (LienAdapter,),
                {"config": cfg, "source_id": sid, "pii_fields": cfg.pii_fields,
                 "append_polls": bool(cfg.get("append_polls")),
                 "single_store": bool(cfg.get("single_store")),
                 "adapter_version": str(cfg.get("adapter_version") or "1"),
                 "__module__": __name__})  # fmt: skip


def all_lien_adapters(directory: Path = LIENS_DIR) -> list[type[LienAdapter]]:
    """One adapter class per config, except one held out with `enabled: false` (still checked)."""
    cfgs = [load_lien_config(p) for p in sorted(directory.glob("*.yaml"))]
    return [lien_adapter_for(cfg) for cfg in cfgs if cfg.get("enabled", True) is not False]
