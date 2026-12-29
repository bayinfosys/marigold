# Workplan 2026-12-29-application-page: application page

## Goal

A person opens `/apps/<name>/` and sees the application's web page.

## Decisions

1. `/apps/<name>/` is what the application serves at `/`. There is
   nothing to declare in marigold.toml.
2. The API stays under `/apps/<name>/api`, so each operation has one
   address. The page's scripts, styles and images are under it too.
3. `/apps/<name>` redirects to the address with the slash, so that the
   page's relative addresses start in the right place.
4. The page is read with GET and HEAD alone.
5. An application with no page gives its own 404.

## Tasks

0000  A page at the application's address

## Dropped
