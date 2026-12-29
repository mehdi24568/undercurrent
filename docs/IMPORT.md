# Importing your own data

**Your data → Import** takes a file, a web address or a copied table. It shows how the table was understood, you correct what is wrong, and only then is anything stored. Everything stays on your computer.

## 1. What can be read

| Kind | Notes |
|---|---|
| Excel `.xlsx`, `.xlsm`, `.xls` | Every sheet. Values only: formulas are read as their last result |
| OpenDocument `.ods` | Every sheet |
| CSV, TSV and other text tables | Comma, semicolon, tab, pipe or fixed-width columns. The encoding is recognised (UTF-8, UTF-16, Windows and others) |
| JSON, JSON Lines | A list of records, a list of lists or lists by column, wherever the file keeps them |
| XML | The element that repeats becomes the lines, with everything inside it |
| Web pages | Every table in the page. A name or date that covers several lines counts for each of them, an amount only once |
| SQLite databases | Every table |
| ZIP and GZIP | The files inside |
| Copied cells | From Excel, a web page or a text |

The content decides, not the ending of the name. Limits: 200 MB per file (`UC_MAX_UPLOAD_MB`), two million lines and 2,000 columns per table.

**What cannot be read:** PDF, pictures, Parquet and Arrow files, 7-Zip and RAR archives, workbooks protected by a password. The application names the reason and says what to do instead. Some sites want a sign-in or answer browsers only, Wikipedia and the U.S. bank regulator FDIC among them. Open those in your browser, then save the file or copy the table.

## 2. What is worked out, and what is asked

* **Header line.** Titles and descriptions above a table are skipped and shown as such. Years and quarters can name columns. You can choose another line.
* **Numbers.** `1.234,56`, `1,234.56`, `1 234,56`, `(1,200)`, `€ 3.4m`, `8.5 %` and `525 bps` are understood. Decimal comma or point is decided for a whole column, from the cells that leave no doubt.
* **Dates.** `30.06.2029`, `6/30/2029`, `30 juin 2029`, `Q3 2026` and Excel's day numbers. Day and month are decided for the whole column.
* **Times.** Kept where they tell lines apart, as with hourly prices. A time in seconds or milliseconds since 1970 is shown in UTC. Other times stay as the file writes them.
* **Letters behind figures.** `3.4m` is a size. `5.2 b` among figures such as `5.1` is a remark of a statistics office. The column says which was assumed.
* **If a column can be read in two ways, you are asked.** `03/04/2026` everywhere, for example. Nothing is guessed silently.
* **Columns.** Names in English, French, German, Spanish, Italian, Portuguese and Dutch are matched to their meaning. Each choice can be changed.
* **Units.** *In thousands* or *TEUR* above a table sets the unit.
* **Currency.** Filled in when the file names one. Otherwise you enter it. No currency is assumed.
* **An empty cell stays empty.** `n/a`, `-` and similar count as empty. A cell that cannot be read is listed with its line number.

## 3. Three things a table can become

| | Needs | You get |
|---|---|---|
| **A portfolio** | A company and a value for each line, a balance date and a currency. Everything else is optional | All portfolio views: exposure, concentration, relationships, changes, timeline, scenarios, sources |
| **Values over time** | A date column and at least one number | A chart, and the table below it |
| **Any other table** | – | Sorting, filters, sums and grouping over all lines |

**Several dates.** If the file has a column with the balance date, every date is stored. Otherwise press *Import another date* on the portfolio's Sources page. Changes and timeline then work.

**Several currencies.** If a column names the currency of each line, amounts are converted with the reference rate of the European Central Bank for the balance date, or the last business day before it. The report names every rate used. A line in a currency without a rate is left out and listed.

## 4. Totals

A total printed as a line must not count as a company. It is recognised by its word in seven languages (*Total*, *Summe*, *Somme*, *Suma*, *Totale*, *Totaal*, *Soma*) or, for other words, by arithmetic: a line that equals the sum of the lines above it. *Total Wine & More* stays a company, because its value adds up nothing. The report says so.

The last total of the file is then compared with the sum of the lines. The result, *agrees*, *differs* or *the file states no total*, stands on the Sources page. You can also type a total to check against. A difference is shown and never corrected.

## 5. The report

After each import you see how many lines were taken, which were left out and why with their line numbers, which cells could not be read, which rates were used, and whether the total agrees. Every position keeps its line number. Its page shows the original cells.

## 6. Files on the web

A table that came from an address can be read again with *Fetch it again*. Its columns keep the meaning you gave them. Two examples you can try:

* Holdings of the S&P 500 fund: `https://www.ssga.com/library-content/products/fund-data/etfs/us/holdings-daily-us-en-spy.xlsx`
* Exchange rates since 1999: `https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip`

Only addresses on the public internet are read, never ones inside your own network. The publisher's terms of use apply to you.

## 7. From the command line

```powershell
.\.venv\Scripts\python -m undercurrent import "C:\Data\loans.xlsx" --date 2026-09-30 --currency EUR --name "Loan book"
```

`--as portfolio`, `series` or `table` sets the kind. The answer is the same report as JSON.

## 8. Limits

* The meaning of a column is a proposal from its name and its values. Check it before you import. A wrong choice gives a wrong portfolio that adds up.
* Companies are grouped by their printed name, apart from case and punctuation. Two spellings stay two companies.
* Instrument types are recognised by common words. What is not recognised is shown as *not classified*.
* Merged cells of a workbook keep their value in the first cell only. A table with companies in columns has to be turned first.
