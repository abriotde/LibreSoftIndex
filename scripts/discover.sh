

./source_fdroid.py --apply
./source_wikidata.py --apply
./source_sill.py --apply
./source_github.py --apply
./source_framalibre.py --apply
# ./source_openhub.py # clé API Open Hub requise.
# ./source_alternativeto.py # => error 403 : protection anti-bot

./deduplicate.py --apply --interactive
./validate.py --apply
./publish.py --apply
