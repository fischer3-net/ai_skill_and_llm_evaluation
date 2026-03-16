# Contributing

Thank you for your interest in contributing!

## Adding or Editing Content

All site content lives in `src/content/docs/`. Pages use Markdown (`.md`) or MDX (`.mdx`).

- **Eval layer pages** → `src/content/docs/eval-layers/`
- **Tool reference pages** → `src/content/docs/tools/`
- **Guides** → `src/content/docs/guides/`

## Frontmatter Requirements

Every page must include at minimum:

```yaml
---
title: "Your Page Title"
description: "A short description for SEO and social previews."
---
```

## Running Locally

```bash
npm install
npm run dev
```

## Submitting Changes

1. Fork the repository
2. Create a branch: `git checkout -b feat/my-change`
3. Commit your changes
4. Open a pull request against `main`
