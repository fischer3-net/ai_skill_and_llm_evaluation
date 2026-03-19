// @ts-check
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

// https://astro.build/config
export default defineConfig({
  site: 'https://robertfischer3.github.io',
  base: '/ai_skill_and_llm_evaluation',
  integrations: [
    starlight({
      title: 'AI LLM Evaluation Guide',
      description: 'An open-source guide to testing and evaluating Claude skills and LLM-powered applications.',
      social: [
        {
          icon: 'github',
          label: 'GitHub',
          href: 'https://github.com/robertfischer3/ai_skill_and_llm_evaluation',
        },
      ],
      editLink: {
        baseUrl: 'https://github.com/robertfischer3/ai_skill_and_llm_evaluation/edit/main/',
      },
      sidebar: [
        {
          label: 'Getting Started',
          items: [
            { label: 'Introduction', slug: 'index' },
            { label: 'Quick Start', slug: 'guides/quick-start' },
          ],
        },
        {
          label: 'Guides',
          items: [
            { label: 'Coverage Eval Pattern', slug: 'guides/coverage-eval' },
            {
              label: 'Worked Example: Gemini Pro + Security Requirements',
              slug: 'guides/gemini-security-requirements',
            },
          ],
        },
        {
          label: 'Eval Layers',
          items: [
            { label: 'Overview', slug: 'eval-layers/index' },
            { label: '1. Trigger Accuracy', slug: 'eval-layers/trigger-accuracy' },
            { label: '2. Output Quality', slug: 'eval-layers/output-quality' },
            { label: '3. Regression Testing', slug: 'eval-layers/regression-testing' },
            { label: '4. Variance Analysis', slug: 'eval-layers/variance-analysis' },
            { label: '5. Edge Cases', slug: 'eval-layers/edge-cases' },
            { label: '6. Integration Testing', slug: 'eval-layers/integration-testing' },
            { label: '7. Production Monitoring', slug: 'eval-layers/production-monitoring' },
          ],
        },
        {
          label: 'Tools Reference',
          items: [
            { label: 'Tools Overview', slug: 'tools/index' },
            { label: 'DeepEval', slug: 'tools/deepeval' },
            { label: 'RAGAS', slug: 'tools/ragas' },
            { label: 'LangSmith', slug: 'tools/langsmith' },
            { label: 'Vertex AI Eval', slug: 'tools/vertex-ai' },
            { label: 'Humanloop', slug: 'tools/humanloop' },
            { label: 'MLflow', slug: 'tools/mlflow' },
            { label: 'Arize AI / Langfuse', slug: 'tools/observability' },
          ],
        },
      ],
      customCss: ['./src/assets/custom.css'],
    }),
  ],
});
