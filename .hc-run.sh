#!/bin/sh
cd /mnt/data02/T25ronglin/code/primer/frontend || exit 99
PATH=/usr/local/bin:$PATH
export PATH
exec timeout 280 ./node_modules/.bin/vitest run \
  src/shared/components/layout/HeaderCompressed.review.test.jsx \
  --pool=threads --poolOptions.threads.singleThread=true --reporter=basic
