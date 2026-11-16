# Usage figures

`research_database.json` holds the counts the article reports for the research
database of the group in Kiel, obtained with `research_database.sql` on the date
given in the file. The query returns aggregates only. A study or map is counted
as synthetic when its name says so; a geometry is counted once per distinct
vertex array.

The article also gives a map count for the clinical installation in Kiel. That
installation is a separate instance; its count is the authors' statement and
has no file here.
