# AI LLM Evaluation Guide

An open-source learning site covering how to test and evaluate Claude skills and LLM-powered applications.

**Live site:** [https://robertfischer3.github.io/ai_skill_and_llm_evaluation](https://robertfischer3.github.io/ai_skill_and_llm_evaluation)

## Topics Covered

- The Evals design pattern
- Seven evaluation layers (trigger accuracy → production monitoring)
- Tools: DeepEval, RAGAS, LangSmith, Vertex AI Eval, Humanloop, MLflow, Arize AI, Langfuse
- CI/CD integration with GitHub Actions

## Contributing

Contributions welcome! See [CONTRIBUTING.md](./CONTRIBUTING.md) for guidelines.

## Local Development

```bash
npm install
npm run dev
```

Open [http://localhost:4321](http://localhost:4321) to view the site.

## Deployment

This site deploys automatically to GitHub Pages on every push to `main` via the workflow in `.github/workflows/deploy.yml`.

### First-time GitHub Pages setup

1. Push this repo to GitHub
2. Go to **Settings → Pages**
3. Set **Source** to **GitHub Actions**
4. Push to `main` to trigger the first deployment

## License

MIT
