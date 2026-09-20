"""Corpus and target configuration for the Chorus large-scale study.

SELECTION CRITERIA (stated in the paper for defensibility):

Repositories. We select widely-used, actively-maintained open-source Python
projects spanning eight domains (web/API frameworks, data & ML, developer
tooling, databases, async/infrastructure, scraping/parsing, security, and
end-user applications). We deliberately EXCLUDE tutorial/teaching repositories
(e.g. algorithm-collection repos) because they do not represent production API
usage, and we exclude repositories whose working tree exceeds ~200 MB to keep
the corpus reproducible on commodity hardware.

Targets. We select standard-library functions that (a) have a non-trivial,
documented-or-folkloric contract facet (nullable return, raised exception,
ordering precondition, resource/flag semantics), (b) are statically resolvable
under import-aware matching, and (c) are common enough to yield a usable sample.
Targets are grouped by CONTRACT FACET so results can be analyzed per facet
rather than per arbitrary function.
"""

# --- targets grouped by contract facet -------------------------------------
TARGETS_BY_FACET = {
    "nullable_return": [
        "re.match", "re.search", "re.fullmatch",
        "shutil.which", "inspect.getmodule",
    ],
    "raises_on_bad_input": [
        "json.loads", "json.load", "ast.literal_eval",
        "subprocess.check_output", "struct.unpack",
        "socket.gethostbyname", "random.sample",
    ],
    "ordering_precondition": [
        "itertools.groupby", "bisect.bisect_left", "bisect.insort",
        "heapq.heappush", "heapq.heappop",
    ],
    "resource_lifecycle": [
        "tempfile.NamedTemporaryFile", "tempfile.mkdtemp", "socket.socket",
    ],
    "flag_semantics": [
        "os.makedirs", "shutil.rmtree", "subprocess.run", "json.dumps",
    ],
    "aliasing": [
        "copy.deepcopy", "copy.copy",
    ],
}
TARGETS = [t for group in TARGETS_BY_FACET.values() for t in group]
FACET_OF = {t: f for f, ts in TARGETS_BY_FACET.items() for t in ts}

# --- repositories -----------------------------------------------------------
REPOS = [
    # web / API frameworks & servers
    "pallets/flask", "pallets/click", "pallets/jinja", "pallets/werkzeug",
    "pallets/itsdangerous", "pallets/markupsafe", "encode/starlette",
    "encode/httpx", "encode/uvicorn", "encode/django-rest-framework",
    "tiangolo/fastapi", "tiangolo/typer", "tiangolo/sqlmodel",
    "bottlepy/bottle", "falconry/falcon", "Pylons/pyramid", "cherrypy/cherrypy",
    "tornadoweb/tornado", "aio-libs/aiohttp", "sanic-org/sanic",
    "benoitc/gunicorn", "wagtail/wagtail", "django-cms/django-cms",
    # HTTP / networking
    "psf/requests", "urllib3/urllib3", "httpie/cli", "kennethreitz/records",
    "requests/toolbelt", "paramiko/paramiko", "fabric/fabric",
    # data / ML
    "scikit-learn/scikit-learn", "statsmodels/statsmodels", "networkx/networkx",
    "mwaskom/seaborn", "dask/dask", "optuna/optuna", "mlflow/mlflow",
    "wandb/wandb", "gradio-app/gradio", "streamlit/streamlit",
    "bokeh/bokeh", "altair-viz/altair", "pydata/xarray", "sympy/sympy",
    "huggingface/datasets", "huggingface/tokenizers", "keras-team/keras",
    "pytorch/vision", "scrapinghub/dateparser",
    # developer tooling
    "psf/black", "PyCQA/flake8", "PyCQA/isort", "PyCQA/pylint",
    "PyCQA/bandit", "PyCQA/pycodestyle", "PyCQA/pydocstyle", "python/mypy",
    "google/yapf", "asottile/pyupgrade", "pre-commit/pre-commit",
    "nedbat/coveragepy", "pytest-dev/pytest", "pytest-dev/pytest-cov",
    "pytest-dev/pytest-mock", "tox-dev/tox", "pypa/virtualenv", "pypa/pip",
    "pypa/setuptools", "pypa/build", "pypa/wheel", "pypa/pipenv",
    "python-poetry/poetry", "pdm-project/pdm", "jazzband/pip-tools",
    "sphinx-doc/sphinx", "mkdocs/mkdocs", "squidfunk/mkdocs-material",
    # databases / ORM
    "sqlalchemy/sqlalchemy", "sqlalchemy/alembic", "MagicStack/asyncpg",
    "psycopg/psycopg2", "mongodb/mongo-python-driver", "redis/redis-py",
    "coleifer/peewee",
    # async / task queues / scheduling
    "python-trio/trio", "agronholm/anyio", "celery/celery", "celery/kombu",
    "rq/rq", "Bogdanp/dramatiq", "agronholm/apscheduler", "dbader/schedule",
    # cloud / infra
    "boto/boto3", "boto/botocore", "docker/docker-py",
    "kubernetes-client/python", "localstack/localstack", "pyinfra-dev/pyinfra",
    "open-telemetry/opentelemetry-python",
    # scraping / parsing
    "scrapy/scrapy", "scrapy/parsel", "codelucas/newspaper",
    "ytdl-org/youtube-dl", "yt-dlp/yt-dlp", "html5lib/html5lib-python",
    "pyparsing/pyparsing", "kurtmckee/feedparser", "chardet/chardet",
    # security
    "mitmproxy/mitmproxy", "sqlmapproject/sqlmap", "pyca/cryptography",
    "jpadilla/pyjwt",
    # CLI / TUI
    "Textualize/rich", "Textualize/textual", "tqdm/tqdm", "google/python-fire",
    "urwid/urwid", "prompt-toolkit/python-prompt-toolkit", "tartley/colorama",
    # serialization / validation
    "pydantic/pydantic", "marshmallow-code/marshmallow", "python-attrs/attrs",
    "python-attrs/cattrs", "python-jsonschema/jsonschema",
    "lidatong/dataclasses-json",
    # utility libraries
    "more-itertools/more-itertools", "mahmoud/boltons", "pytoolz/toolz",
    "Suor/funcy", "jd/tenacity", "dateutil/dateutil", "arrow-py/arrow",
    "sdispater/pendulum", "Delgan/loguru", "python-pillow/Pillow",
    "giampaolo/psutil", "jmespath/jmespath.py", "tkem/cachetools",
    "Legrandin/pycryptodome", "samuelcolvin/watchfiles",
    # testing
    "HypothesisWorks/hypothesis", "getmoto/moto", "spulec/freezegun",
    "kevin1024/vcrpy", "robotframework/robotframework", "locustio/locust",
    # science
    "astropy/astropy", "biopython/biopython",
    # notebooks / IDE
    "ipython/ipython", "jupyter/notebook", "jupyterlab/jupyterlab",
    "jupyter/nbconvert", "spyder-ide/spyder", "jupyter/nbformat",
    # applications / services
    "searxng/searxng", "python-telegram-bot/python-telegram-bot",
    "Rapptz/discord.py", "sherlock-project/sherlock", "matrix-org/synapse",
    "kovidgoyal/kitty", "jesseduffield/? placeholder",
]
# drop any accidental placeholders
REPOS = [r for r in REPOS if "?" not in r]
