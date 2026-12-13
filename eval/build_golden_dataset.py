from __future__ import annotations
import csv, hashlib, json
from collections import Counter
from pathlib import Path
from eval.common import load_live_clauses

ROOT=Path(__file__).resolve().parents[1]
DOCS=ROOT/'local_storage/legal-documents/documents/raw'
RENT_ID='426b5453-7421-449d-81f1-5e66150a32d2'
SALE_ID='b540da5c-0518-4918-9a23-534e7a850f28'
FILES={RENT_ID:'a382301a-b58d-422b-9faa-934299093e6b.pdf',SALE_ID:'e475bf8e-ea68-4956-a431-3a1f9ca3b486.pdf'}
RENT_NUM=range(1,127)
# Physical page of each source chunk/section in the rental PDF.
def rent_page(n:int)->int:
    if n<=3:return 1
    if n<=17:return 2
    if n<=33:return 3
    if n<=48:return 4
    if n<=59:return 5
    if n<=78:return 6
    if n<=92:return 7
    if n<=107:return 8
    if n<=123:return 9
    return 10
def sale_page(n:int)->int:
    return 1 if n==1 else 3 if n>=15 else 2

def cid(doc:str,n:int)->str:return f'{doc}-clause-{n:04d}'
def spec(q,a,cat,doc,nums,section,status='NEEDS_REVIEW'):
    return {'question':q,'answer':a,'category':cat,'document_id':doc,'clause_ids':[cid(doc,n) for n in nums],
            'section':section,'status':status}

# Retained legacy questions are edited where the prior reference or answer was wrong, then re-mapped.
specs=[
 spec('What type of agreement is this document?','It is a sample Residential House Rent Agreement.','factual_extraction',RENT_ID,[1],'Document title'),
 spec('Is the rental agreement described as a fictional sample for demonstration and testing?','Yes. It is labeled a sample / fictional legal document for demonstration and document-processing/testing purposes only.','factual_extraction',RENT_ID,[1],'Document scope'),
 spec('On what date and in which city was the sample rental agreement made?','It was made on 1 September 2026 in Pune, Maharashtra, India.','numerical_date',RENT_ID,[1],'Agreement date and place'),
 spec('How much is the refundable security deposit?','The refundable security deposit is INR 96,000.','numerical_date',RENT_ID,[19],'3.1 Security Deposit'),
 spec('What is the stated purpose of the security deposit?','It secures tenant obligations including unpaid rent, tenant-attributable utility dues, and damage beyond reasonable wear and tear.','clause_specific',RENT_ID,[20],'3.2 Purpose'),
 spec('Can the tenant sublet the premises without prior written consent?','No. The tenant must not sublet, license, transfer, or otherwise grant possession of the premises without the landlord’s prior written consent.','clause_specific',RENT_ID,[50],'7.1 No Subletting'),
 spec('What should the parties inspect and record at handover?','They may record the condition of walls, flooring, plumbing fixtures, electrical fittings, appliances, and furniture.','factual_extraction',RENT_ID,[79],'12 Inventory and Condition of Premises'),
 spec('Does the agreement and its schedules supersede prior oral discussions about the tenancy?','Yes. They constitute the parties’ understanding concerning the tenancy and supersede prior oral discussions concerning the same subject matter.','clause_specific',RENT_ID,[109],'19.1 Entire Agreement'),
 spec('How many air conditioners are listed in Schedule A?','Schedule A lists two air conditioners.','numerical_date',RENT_ID,[125],'Schedule A: Sample Inventory'),
 spec('What is an agreement for sale of a house intended to set out, according to the supplied document?','It sets out the terms and conditions of a property sale, including the sale amount and the future date for full payment.','factual_extraction',SALE_ID,[1],'Introductory description'),
 spec('Which parties are identified in the sale-agreement draft?','A is identified as the vendor and B as the purchaser.','factual_extraction',SALE_ID,[1],'Parties'),
 spec('What financial term and payment timing does the introductory text say a sale agreement should include?','It should include the amount at which the property is sold and the future date for full payment.','numerical_date',SALE_ID,[1],'Introductory description'),
 spec('What execution and signature details appear in the sale agreement’s closing section?','The closing section provides for the parties to sign and deliver the agreement and identifies Shri A as vendor and Shri B as purchaser.','factual_extraction',SALE_ID,[15],'Execution and signatures'),
 spec('Does the sale-agreement closing section provide space for witnesses?','Yes. It provides space for two witnesses.','factual_extraction',SALE_ID,[16],'Witnesses'),
 spec('How are the vendor and purchaser identified in the signature section?','The vendor is shown as Shri A and the purchaser as Shri B; these are placeholders in the draft.','factual_extraction',SALE_ID,[15],'Execution and signatures'),
 spec('What is the exact sale price stated in the draft?','The supplied document does not contain sufficient information to answer this question.','unanswerable',SALE_ID,[],'1 Sale price','UNANSWERABLE'),
 spec('What is the tenant’s passport number?','The supplied document does not contain sufficient information to answer this question.','unanswerable',RENT_ID,[],'Tenant identification','UNANSWERABLE'),
 spec('Which exact bank account number must the tenant use to pay rent?','The supplied document does not contain sufficient information to answer this question.','unanswerable',RENT_ID,[],'2.3 Payment Method','UNANSWERABLE'),
 spec('What late charge may apply after the grace period?','A late charge of INR 500 per delayed month may apply after a five-day grace period, subject to applicable law.','numerical_date',RENT_ID,[16],'2.4 Late Payment'),
 spec('What is the monthly rent amount?','The monthly rent is INR 32,000 (Rupees Thirty-Two Thousand only).','numerical_date',RENT_ID,[13],'2.1 Monthly Rent'),
 spec('Can the tenant normally use the security deposit to pay the final month’s rent?','No. The tenant must not ordinarily treat the deposit as final-month rent unless the landlord agrees in writing.','clause_specific',RENT_ID,[21],'3.3 No Adjustment'),
 spec('What must the tenant do when the agreement terminates or expires?','The tenant must vacate, remove personal belongings, return keys and access devices, and deliver the premises in reasonably clean condition, subject to ordinary wear and tear.','clause_specific',RENT_ID,[77],'11.5 Handover'),
 spec('Which courts or authorities have jurisdiction over disputes under the rental agreement?','Subject to applicable tenancy law and mandatory jurisdictional rules, courts or competent authorities with jurisdiction over the premises’ location have jurisdiction.','factual_extraction',RENT_ID,[101],'16.3 Jurisdiction'),
 spec('Can either party terminate for convenience during the first six months?','The parties intend that neither will terminate for convenience during the first six months except by mutual agreement or where termination is otherwise permitted by the agreement or applicable law.','clause_specific',RENT_ID,[118],'20.1 Lock-In'),
 spec('Does the agreement provide a rent-free period?','No rent-free period applies unless it is expressly recorded in a signed written addendum.','clause_specific',RENT_ID,[119],'20.2 Rent-Free Period'),
 spec('Under Schedule B, what are the rent, deposit, and term for the tenancy starting 1 September 2026?','Monthly rent is INR 32,000, the security deposit is INR 96,000, and the term is 24 months starting 1 September 2026.','numerical_date',RENT_ID,[126],'Schedule B: Payment Summary'),
 spec('What must the tenant do at move-out, and when is the deposit balance returned?','The tenant must vacate, remove belongings, return keys/access devices, and deliver the premises reasonably clean, subject to ordinary wear and tear. The remaining deposit is returned after vacant possession and reasonable determination of outstanding charges, subject to permitted deductions.','multi_hop',RENT_ID,[77,22],'11.5 Handover; 3.4 Refund'),
 spec('Starting on 1 September 2026, how long is the initial restriction on termination for convenience?','The special condition states an intended six-month period, subject to mutual agreement or other termination permitted by the agreement or applicable law.','multi_hop',RENT_ID,[6,118],'1.2 Term; 20.1 Lock-In'),
 spec('What is the complete address and flat number of the rental premises?','The premises are Flat 402, Maple Residency, Baner, Pune.','factual_extraction',RENT_ID,[1],'Premises description'),
 spec('What notice period does the rental agreement require either party to give to terminate the tenancy?','The supplied document does not contain sufficient information to answer this question.','unanswerable',RENT_ID,[],'Termination notice','UNANSWERABLE'),
 spec('What exact question about a house-sale registration date can be answered from the supplied draft?','The supplied document does not contain sufficient information to answer this question.','unanswerable',SALE_ID,[],'Registration date','UNANSWERABLE'),
 spec('What does the quiet-enjoyment clause promise the tenant?','Subject to compliance with the agreement, the tenant is entitled to peaceful use and occupation without unreasonable interference by the landlord.','clause_specific',RENT_ID,[11],'1.7 Quiet Enjoyment'),
 spec('What notice and opportunity must be provided for a material default that can reasonably be cured?','Where legally required and reasonably capable of cure, the defaulting party must receive written notice describing the breach and a reasonable opportunity to cure it.','clause_specific',RENT_ID,[67],'10.2 Notice to Cure'),
 spec('How much notice is ordinarily required before the landlord inspects the premises?','Reasonable prior notice, ordinarily at least twenty-four hours, except in emergencies.','numerical_date',RENT_ID,[10],'1.6 Inspection'),
 spec('How are routine owner-payable society charges and tenant-caused charges allocated?','The landlord bears routine owner-payable society/building charges. The tenant bears charges specifically arising from tenant use, tenant-caused penalties, and optional services requested by the tenant.','comparison',RENT_ID,[25],'3.7 Society Charges'),
 spec('What approval is required for a permanent fixture installed by the tenant, and what happens to it at expiry?','Written approval is required. Unless otherwise agreed, the fixture remains with the premises at expiry or is removed at the tenant’s expense.','clause_specific',RENT_ID,[45],'6.2 Permanent Fixtures'),
 spec('What may the tenant do during an emergency repair presenting immediate risk?','The tenant may take reasonable temporary steps and must notify the landlord as soon as practicable.','clause_specific',RENT_ID,[40],'5.6 Emergency Repairs'),
 spec('What does the agreement say about discussion and mediation of disputes?','The parties first attempt direct good-faith discussion. If a material dispute remains, they may mutually attempt mediation before proceedings where legally appropriate.','multi_hop',RENT_ID,[99,100],'16.1 Discussion; 16.2 Mediation'),
 spec('Who bears conveyance-deed preparation, stamp, and registration expenses under the sale template?','The purchaser bears those expenses and the other stated out-of-pocket expenses.','factual_extraction',SALE_ID,[14],'Clause 12: Expenses'),
 spec('If title is unclear, what refund does the sale template provide and what detail is left blank?','The vendor must refund the earnest money without interest within a number of days, but the number of days is left blank in the template.','complex_contextual',SALE_ID,[7],'Clause 5: Unclear Title'),
 spec('What interest rate applies if the vendor refunds earnest money late?','The supplied document does not contain sufficient information to answer this question.','unanswerable',SALE_ID,[],'Clause 5: Late refund interest','UNANSWERABLE'),
]
# Drop the five redundant numerical variants and four overlapping clause questions from the old set; add a balanced, unique set below.
extras=[
 spec('How do the rent due date, payment method, and possible late charge fit together?','Rent is INR 32,000, due on or before the fifth calendar day each month, ordinarily by bank transfer to an account designated in writing. A charge of INR 500 per delayed month may apply after a five-day grace period, subject to applicable law.','multi_hop',RENT_ID,[13,14,15,16],'2. Rent and Payment'),
 spec('What may the security deposit cover, and how does the landlord account for deductions when returning it?','The INR 96,000 deposit secures obligations including unpaid rent, tenant utility dues, and damage beyond reasonable wear and tear. The remaining amount is returned after vacant possession and reasonable determination of charges; the landlord must give a reasonable statement for material deductions.','multi_hop',RENT_ID,[19,20,22,23],'3. Security Deposit, Utilities and Charges'),
 spec('How do the agreement term and renewal conditions fit together?','The initial term is 24 months from 1 September 2026 through 31 August 2028 unless ended earlier. Renewal is not automatic; the parties may execute a written renewal or fresh agreement at least 30 days before expiry.','multi_hop',RENT_ID,[6,8],'1.2 Term; 1.4 Renewal'),
 spec('How is a renewal made, and how may rent change in a renewed term?','Renewal is not automatic; the parties may execute a written renewal or fresh agreement at least 30 days before expiry. For a mutually agreed renewal after the initial term, rent may be revised by written agreement.','multi_hop',RENT_ID,[8,17],'1.4 Renewal; 2.5 Revision'),
 spec('Compare the tenant’s potential responsibility for routine minor repairs with responsibility for structural repairs.','Minor consumable or routine repairs from ordinary use may be the tenant’s responsibility where customary and legally permissible. Structural repairs and major defects not caused by tenant misuse are generally the landlord’s responsibility, subject to law.','comparison',RENT_ID,[36,37],'5.2 Minor Repairs; 5.3 Major Repairs'),
 spec('Compare tenant-caused damage with ordinary wear and tear under the agreement.','Damage caused by tenant negligence, misuse, unauthorised alteration, or deliberate conduct may be repaired at the tenant’s reasonable cost. Normal deterioration from ordinary residential use is not tenant-caused damage.','comparison',RENT_ID,[38,82],'5.4 Damage by Tenant; 12.3 Wear and Tear'),
 spec('Compare who pays consumption-based utility costs with who pays ownership-related taxes.','The tenant pays for electricity, piped gas, internet, telephone, and other consumption-based services used by the tenant unless stated otherwise. The landlord is responsible for property taxes and ownership-related statutory charges unless law or a written agreement provides otherwise.','comparison',RENT_ID,[24,26],'3.6 Utilities; 3.8 Taxes'),
 spec('How does the agreement limit use of personal information and permit disclosure?','Personal information exchanged may be used for tenancy administration only to the extent reasonably necessary and lawful. Disclosure is permitted where required by law or specified authorities/parties, or with the relevant party’s consent.','comparison',RENT_ID,[104,105],'17.1 Personal Data; 17.2 Disclosure'),
 spec('How do the tenant’s early-termination notice and the first six-month lock-in condition interact?','The tenant may request early termination with 60 days’ written notice, subject to applicable lock-in periods, compensation, and law. The special condition says neither party intends to terminate for convenience during the first six months except by mutual agreement or where otherwise permitted.','complex_contextual',RENT_ID,[75,118],'11.3 Early Termination; 20.1 Lock-In'),
 spec('What steps does the agreement describe for an unpaid-rent default that can be cured?','Where legally required and reasonably capable of cure, the defaulting party receives written notice and a reasonable opportunity to cure. If rent remains unpaid beyond the grace period, the landlord may issue a written demand and exercise lawful remedies.','complex_contextual',RENT_ID,[67,68],'10.2 Notice to Cure; 10.3 Non-Payment'),
 spec('What happens to performance and already-due payments during a force-majeure event?','A party is not treated as in breach solely because performance is temporarily prevented by circumstances beyond reasonable control, to the extent recognised by applicable law. Payment obligations already due are not automatically extinguished unless required by law or separately agreed.','complex_contextual',RENT_ID,[107],'18 Force Majeure'),
 spec('What does the sale template require about vacant possession and execution of the conveyance deed?','The vendor must hand over vacant possession when the conveyance deed is executed and registered. The vendor must execute the deed for the purchaser or nominee on receipt of the balance consideration.','complex_contextual',SALE_ID,[9,12],'Clauses 7 and 10: Possession and Conveyance'),
]
# Apply category corrections and remove the three stale/duplicate items retained in the previous draft.
removed={'What is the refundable security deposit?','The security deposit equals how many months of the initial monthly rent?','How many ceiling fans are listed in Schedule A?','How many LED fixtures are included in the sample inventory?','Can the tenant grant possession of the premises to another person without written consent?','Which part of the rental agreement deals with subletting, assignment and sharing?','What constitutes the parties’ understanding concerning the tenancy under the entire-agreement provision?','Which provision addresses earlier oral discussions about the rental arrangement?','On what date was the house sale registered?','How are the vendor and purchaser identified in the signature section?','What exact question about a house-sale registration date can be answered from the supplied draft?','Can either party terminate for convenience during the first six months?'}
specs=[s for s in specs if s['question'] not in removed]
specs.extend(extras)
# Align answerable question labels with the requested distribution.
# Use authentic clause text from the live database; exact clause IDs are the retrieval ground truth.
doc_ids=[RENT_ID,SALE_ID]
clauses,_=load_live_clauses(doc_ids)
byid={c.clause_id:c for rows in clauses.values() for c in rows}
for s in specs:
    for cid0 in s['clause_ids']:
        if cid0 not in byid: raise ValueError(f'Unknown relevant clause ID {cid0}')
    if s['status']=='UNANSWERABLE' and s['answer']!='The supplied document does not contain sufficient information to answer this question.':
        raise ValueError(f'Bad unanswerable reference: {s["question"]}')

def page_for(doc,cid0):
    n=int(cid0.rsplit('-',1)[1]); return rent_page(n) if doc==RENT_ID else sale_page(n)
def norm(s:str)->str:return ' '.join(s.split()).replace('\ufffd','—')
def source_hash(doc):return hashlib.sha256((DOCS/FILES[doc]).read_bytes()).hexdigest()
jsonl=[]; ragas=[]; review=[]
for i,s in enumerate(specs,1):
    contexts=[]; refs=[]; pages=[]
    for cid0 in s['clause_ids']:
        c=byid[cid0]; excerpt=norm(c.text); page=page_for(s['document_id'],cid0)
        contexts.append(excerpt); pages.append(page)
        refs.append({'document_id':s['document_id'],'clause_id':cid0,'heading':c.heading,'page_number':page,'excerpt':excerpt})
    unans=s['status']=='UNANSWERABLE'
    if unans: contexts=[]; refs=[]; pages=[]
    localname=FILES[s['document_id']]
    obj={'id':f'GOLD-{i:03d}','user_input':s['question'],'reference':s['answer'],'reference_contexts':contexts,
         'metadata':{'category':s['category'],'document_id':s['document_id'],'document_filename':localname,
         'source_sha256':source_hash(s['document_id']),'page_numbers':sorted(set(pages)),'section':s['section'],
         'verification_status':s['status'],'relevant_clause_ids':s['clause_ids'] if not unans else [],
         'supporting_chunk_ids':[]}}
    jsonl.append(obj)
    ragas.append({'query_id':obj['id'],'document_id':s['document_id'],'question':s['question'],'ground_truth_answer':s['answer'],
                  'answerable':not unans,'category':s['category'],'relevant_clause_ids':s['clause_ids'] if not unans else [],
                  'source_references':refs,'review_status':s['status']})
    review.append({'id':obj['id'],'question':s['question'],'reference_answer':s['answer'],'reference_evidence':' || '.join(contexts),
                   'document_id':s['document_id'],'document_filename':localname,'page_numbers':';'.join(map(str,sorted(set(pages))),),
                   'section':s['section'],'category':s['category'],'verification_status':s['status'],'relevant_clause_ids':';'.join(s['clause_ids'])})
# The project runner currently loads a JSON array using this schema.
out=ROOT/'eval'; out.mkdir(exist_ok=True)
(out/'golden_dataset.jsonl').write_text('\n'.join(json.dumps(x,ensure_ascii=False) for x in jsonl)+'\n',encoding='utf-8')
(out/'golden_ragas.json').write_text(json.dumps(ragas,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
with (out/'golden_dataset_review.csv').open('w',newline='',encoding='utf-8-sig') as f:
    w=csv.DictWriter(f,fieldnames=list(review[0]));w.writeheader();w.writerows(review)
cats=Counter(s['category'] for s in specs); statuses=Counter(s['status'] for s in specs); multi=sum(len(s['clause_ids'])>1 for s in specs)
summary=f'''# Golden RAG Evaluation Dataset\n\n## Dataset summary\n\n- **Questions:** {len(specs)}\n- **Answerable:** {sum(n for k,n in statuses.items() if k!='UNANSWERABLE')}\n- **Unanswerable:** {statuses.get('UNANSWERABLE',0)}\n- **Multi-context questions:** {multi}\n- **Verification labels:** {dict(statuses)}\n- **RAGAS input:** `golden_ragas.json` follows the fields consumed by `eval.ragas_benchmark`; run it with the compatible Poetry Python 3.13 environment.\n- **Exact evidence:** extracted from the live clause records used by the evaluator; every answerable item carries the clause IDs used as retrieval relevance labels. Physical PDF page numbers are 1-based.\n- **Sources:** fictional rent agreement `{FILES[RENT_ID]}` and draft house-sale template `{FILES[SALE_ID]}`. IDs are the live backend document IDs; source PDF SHA-256 hashes are in JSONL metadata.\n\n## Category distribution\n\n| Category | Count | Share |\n|---|---:|---:|\n'''+''.join(f'| {k} | {v} | {v/len(specs):.0%} |\n' for k,v in sorted(cats.items()))+'''\n\n## Review and limits\n\n- Questions and answers were LLM-assisted, so every answerable entry is marked `NEEDS_REVIEW` until a human verifies it. They can be run for provisional RAGAS values, but those scores must not be presented as final gold-standard evaluation results before review.\n- Unanswerable items use the required standard answer and empty reference-context arrays. The sale template has literal blanks for monetary/date fields.\n- The rent document is explicitly fictional and for demonstration/testing; this dataset reports its text, not legal advice. The sale PDF is an unfilled draft template.\n- Other repository documents were excluded: the scanned Law Commission report produced noisy OCR; the Constitution and contract-law textbook are outside this focused contract fixture set.\n- Clause contexts use the live indexed clause text rather than whole PDF pages. Replacement glyphs from extraction were normalized to em dashes; visually inspect those punctuation marks.\n- RAGAS uses the configured Groq model for answer generation and metric judging and caches completed calls. See `results/golden_evaluation_report.md` for the measured partial run.\n'''
(out/'dataset_summary.md').write_text(summary,encoding='utf-8')
# Guard schema, size, uniqueness, and target distribution.
assert len(specs)==50 and len({s['question'] for s in specs})==50
assert len(ragas)==50
assert cats==Counter({'factual_extraction':10,'numerical_date':8,'clause_specific':10,'multi_hop':7,'comparison':5,'unanswerable':5,'complex_contextual':5})
for obj in jsonl:
    if obj['metadata']['verification_status']=='UNANSWERABLE': assert not obj['reference_contexts'] and not obj['metadata']['relevant_clause_ids']
for row in ragas:
    assert row['document_id'] in clauses
    if row['answerable']: assert row['relevant_clause_ids'] and row['source_references']
print('created',len(specs),'questions; categories=',dict(cats),'statuses=',dict(statuses),'multi=',multi)



