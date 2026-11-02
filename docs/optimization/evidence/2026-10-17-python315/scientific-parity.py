"""同一 vendored Primer3 在 3.14/3.15 的固定合成输入对照。"""
import hashlib,json,random
import primer3
rows=[]
for seed in (7,42,315):
 rng=random.Random(seed);sequence=''.join(rng.choice('ACGT') for _ in range(2000))
 result=primer3.bindings.design_primers({'SEQUENCE_ID':f'parity-{seed}','SEQUENCE_TEMPLATE':sequence},{'PRIMER_NUM_RETURN':5,'PRIMER_PRODUCT_SIZE_RANGE':[[100,300]]})
 assert result['PRIMER_PAIR_NUM_RETURNED']>0,result
 rows.append({'seed':seed,'template_sha256':hashlib.sha256(sequence.encode()).hexdigest(),'result':result})
print(json.dumps(rows,sort_keys=True))
