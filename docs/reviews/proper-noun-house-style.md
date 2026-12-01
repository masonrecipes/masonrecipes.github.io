# Proper nouns in ingredient house style

PR body note: Add Mexican and Dijon to the shared proper-noun restoration list so recipe submissions and Markdown formatting retain their capitals. Update existing recipe text to match. New proper nouns outside this list still need a list entry in `submit-worker/recipe-style.json`.

The scan covered ingredient sections in all 125 Markdown files under `docs/recipes`. All other capitalized ingredient names already had restoration entries. Dijon was already lowercase in the flank steak marinade recipe and is corrected by this change.

The regression test uses synthetic Mexican-blend cheese and Dijon mustard ingredients, with canonical, lowercase and uppercase inputs. It checks direct normalization, website ingredient groups, and Markdown ingredient lists and subgroups. Sugar must still become lowercase. The expected strings follow the house-style requirement; the test rejects lowercased proper nouns and preserved capitals on ordinary ingredient words.
