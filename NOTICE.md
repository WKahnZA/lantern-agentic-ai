# Notices

## Catalogue records

Source : base Joconde, Ministère de la Culture, sous Licence Ouverte / Open Licence 2.0 ([etalab.gouv.fr/licence-ouverte-open-licence](https://www.etalab.gouv.fr/licence-ouverte-open-licence)). Extraction du 15 septembre 2026.

The records are adapted for the worked example. The holding institution is replaced by MNAR, the Musée National des Arts Réunis, a fictional museum. The real holder is kept in each record's `source_museum` field. Titles and descriptions are kept as the national catalogue gives them, including historic wording that the museum's curators would review before publication.

`data/joconde_curate.py` downloads the open data from data.gouv.fr and rebuilds the curated set.

## Photographs

The scripts in `data` copy photographs from the Ministry's photo library only where a record carries an open licence (`data/make_open_licence_list.py`). Each photograph keeps the licence and credit its record gives. No photograph is stored in this repository.

## Images in this repository

The assistant portraits in `docs/images/assistants` are generated art, made for this project.

## Azure prices

`data/raw/price-list.json.gz` is a snapshot of the public Azure Retail Prices API, used by `infra/price-check.ps1` and its tests.
