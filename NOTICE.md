# Data and attribution

The MIT license covers original code in this repository. It does not relicense external datasets, third-party commands, quoted source material or upstream software.

- The historical coding-agent study uses [Nebius SWE-agent trajectories](https://huggingface.co/datasets/nebius/SWE-agent-trajectories), attributed to Nebius and distributed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The derived tables and extracted text select and classify portions of the upstream runs.
- The frontier analysis uses runs submitted by their authors to [SWE-bench experiments](https://github.com/SWE-bench/experiments) and [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) tasks. Consult the originating submission, dataset and benchmark repository for applicable terms before redistributing their material.
- The publication and canary fixtures are synthetic. Saved model reports and judge outputs are experimental records. The repository's code license grants no additional rights to third-party material they may contain.

The [trajectory methods](gap-aware-ledger/trajectories/README.md) document sampling, exclusions and transformations.
