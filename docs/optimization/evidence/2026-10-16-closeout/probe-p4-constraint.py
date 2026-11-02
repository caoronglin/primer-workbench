import json,random
from primer3.bindings import design_primers
rng=random.Random(7)
seq=''.join(rng.choice('ACGT') for _ in range(540))
args={'PRIMER_NUM_RETURN':5,'PRIMER_PRODUCT_SIZE_RANGE':[[60,540]]}
for tag,value in [('none',None),('SEQUENCE_PRIMER_PAIR_OK_REGION_LIST',[[0,70,470,70]]),('SEQUENCE_PRIMER_PAIR_OK_REGION_LIST',[[300,70,400,70]])]:
 try:
  result=design_primers({'SEQUENCE_TEMPLATE':seq,**({tag:value} if value is not None else {})},args)
  pairs=[{'left':result[f'PRIMER_LEFT_{i}'],'right':result[f'PRIMER_RIGHT_{i}']} for i in range(result['PRIMER_PAIR_NUM_RETURNED'])]
  print(json.dumps({'tag':tag,'value':value,'pairs':pairs}))
 except Exception as exc: print(json.dumps({'tag':tag,'value':value,'error':str(exc)}))
