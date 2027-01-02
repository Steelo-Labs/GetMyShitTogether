# run.sh PROJECT: the project's own checks, each one whatever the others say
p=$1; here=$PWD; mkdir -p out; cd project
t() { n=$1; shift; if timeout 1200 bash -c "$*" > "$here/out/$n.log" 2>&1; then echo "$n ok"; else echo "$n FAILS"; fi | tee -a "$here/out/summary.txt"; }
case $p in
papra)
  t install pnpm i
  t packages "pnpm -r --parallel -F './packages/*' build"
  t astro "pnpm -r --parallel -F ./apps/docs -F ./apps/website astro sync"
  t lint pnpm check:quiet
  t images "pnpm --filter @papra/app-server test:int:pull-images"
  t tests pnpm test
  t apps "pnpm -r --parallel -F './apps/*' -F ./packages/search-parser/demo build"
  t smoke "pnpm -F @papra/app-server test:smoke"
  t types "pnpm -r --no-bail --if-present typecheck" ;;
shynet)
  t pre 'poetry run pip install "Cython<3.0" "pyyaml==5.4.1" "django-allauth==0.45.0" --no-build-isolation'
  t install poetry install
  sed 's/^DB_HOST=.*/DB_HOST=localhost/' TEMPLATE.env > .env; export DB_HOST=localhost
  t check poetry run ./shynet/manage.py check
  t migrations poetry run ./shynet/manage.py makemigrations --check --dry-run
  t tests "cd shynet && poetry run python manage.py test dashboard core analytics api"
  t alltests "cd shynet && poetry run python manage.py test"
  t templates "cd shynet && poetry run python $here/templates.py shynet.settings"
  ;;
pinry)
  t install pip install -r requirements-dev.txt
  t flake8 flake8
  t check python manage.py check
  t migrations python manage.py makemigrations --check --dry-run
  t tests python manage.py test
  t webinstall "cd pinry-spa && pnpm install"
  t weblint "cd pinry-spa && pnpm exec eslint --ext .js,.vue src"
  t webbuild "cd pinry-spa && pnpm build"
  t docker docker build . ;;
esac
cat "$here/out/summary.txt"
