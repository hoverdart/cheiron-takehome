# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

React, TypeScript, and Vite as requested for the optional assignment frontend.

## Users

Clinical research analysts exploring study activity and technical evaluators inspecting how the service arrives at a chart.

## Product Purpose

Turn a plain-language question about the ClinicalTrials.gov registry into an inspectable visualization. Success means the analyst can understand the scope of a result, find the studies behind a value, and carry the exact response into further review.

## Capabilities and Constraints

The backend interprets questions and supplies the versioned visualization, counts, coverage, and citations. The frontend renders that contract. The units are registered studies. The source is ClinicalTrials.gov.

## Evidence on Hand

Five recorded request/response pairs and a registry audit manifest are in `examples/`. The live API is available through the backend with server-side credentials.

## Product Principles

- Keep the question and its resolved scope easy to compare.
- Attach provenance to each value, including graph relationships.
- Label recorded results, pending queries, and errors as they occur.
- Make charts and their data available through equivalent keyboard-accessible paths.
