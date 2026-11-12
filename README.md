# leipzig-entsiegelung

What is this about? One or two sentences: which question does it answer, and what is the result?

## Setup

```bash
conda env create -f environment.yml
conda activate leipzig-entsiegelung
```

After adding packages to `environment.yml`:

```bash
conda env update -f environment.yml --prune
```

## Data

| What | Source | License |
|---|---|---|
| *what the data shows* | [*provider*](https://example.org), downloaded *YYYY-MM-DD* | *license* |

Data is not versioned. It lives in `data/`, which Git ignores apart from the empty folder.

## Structure

The layout follows [Cookiecutter Data Science](https://cookiecutter-data-science.drivendata.org/).

| Folder | Contents |
|---|---|
| `notebooks/` | Jupyter notebooks for exploration and analysis |
| `src/` | reusable Python code |
| `data/` | data (not in the repo) |
| `results/` | figures and tables |
