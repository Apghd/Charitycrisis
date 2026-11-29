import duckdb,sys,os
os.chdir(sys.argv[1]); c=duckdb.connect()
def q(title,sql,n=40):
    print(f"\n# {title}")
    for r in c.execute(sql).fetchmany(n): print("  ", tuple(round(x,3) if isinstance(x,float) else x for x in r))
c.execute("""create view scope as select * from 'charity.parquet' where charity_registration_status='Registered' and linked_charity_number=0 and latest_income>500000""")
c.execute("""create view pb as select p.* from 'charity_annual_return_partb.parquet' p join scope using(organisation_number)""")
c.execute("""create view pbl as select * from pb where latest_fin_period_submitted_ind""")
q("removed charities: do they keep AR history / partb?","""select count(distinct c.organisation_number), count(distinct h.organisation_number), count(distinct p.organisation_number)
 from 'charity.parquet' c left join 'charity_annual_return_history.parquet' h using(organisation_number) left join 'charity_annual_return_partb.parquet' p using(organisation_number)
 where c.charity_registration_status='Removed' and c.linked_charity_number=0 and c.date_of_removal>='2022-01-01'""")
q("removed since 2022 by year, with insolvent flag","select year(date_of_removal),count(*),sum(charity_insolvent::int) from 'charity.parquet' where charity_registration_status='Removed' and linked_charity_number=0 and date_of_removal>='2019-01-01' group by 1 order by 1")
q("partb latest: null counts (reserves, funds_unrestricted, exp_total, inc_total)","select count(*), count(reserves), count(funds_unrestricted), count(expenditure_total), count(income_total_income_and_endowments), count(assets_cash) from pbl")
q("reserves vs funds_unrestricted: share reserves<=unrestricted, share equal","select avg((reserves<=funds_unrestricted)::int), avg((reserves=funds_unrestricted)::int), avg((reserves=0)::int) from pbl where reserves is not null and funds_unrestricted is not null")
q("partb income vs charity.latest_income match","select avg((abs(p.income_total_income_and_endowments - s.latest_income)<1)::int) from pbl p join scope s using(organisation_number)")
c.execute("""create view m as select organisation_number, reserves, funds_unrestricted, expenditure_total e, income_total_income_and_endowments i,
   reserves/nullif(expenditure_total,0)*12 res_m, funds_unrestricted/nullif(expenditure_total,0)*12 unr_m, (i-e)/nullif(i,0)*100 surplus_pct from pbl""")
q("reserves months: pctiles p5,p10,p25,p50,p75 | share<0, <3, <1, null","select quantile_cont(res_m,[0.05,0.1,0.25,0.5,0.75]), avg((res_m<0)::int), avg((res_m<3)::int), avg((res_m<1)::int), avg((res_m is null)::int) from m")
q("unrestricted funds months: same","select quantile_cont(unr_m,[0.05,0.1,0.25,0.5,0.75]), avg((unr_m<0)::int), avg((unr_m<3)::int) from m")
q("deficit: share in deficit; deficit% pctiles among deficits p50,p75,p90","select avg((surplus_pct<0)::int), quantile_cont(-surplus_pct,[0.5,0.75,0.9]) filter (where surplus_pct<0), avg((surplus_pct<-5)::int),avg((surplus_pct<-10)::int),avg((surplus_pct<-20)::int) from m")
# consecutive deficits using AR history (longer, all sizes), latest years first
c.execute("""create view hist as select h.organisation_number, h.fin_period_end_date, h.total_gross_income i, h.total_gross_expenditure e,
   row_number() over (partition by h.organisation_number order by h.fin_period_end_date desc) rn
   from 'charity_annual_return_history.parquet' h join scope using(organisation_number) where h.total_gross_income is not null""")
q("AR history years available per scoped charity","select n,count(*) from (select organisation_number,count(*) n from hist group by 1) group by 1 order by 1")
q("consecutive deficit years from latest (gross inc vs exp, AR history): 0..5","""
 with d as (select organisation_number, rn, (e>i) def from hist where rn<=6),
 s as (select organisation_number, coalesce(min(rn) filter (where not def),7)-1 streak from d group by 1)
 select streak,count(*), round(count(*)*100.0/sum(count(*)) over(),1) from s group by 1 order by 1""")
q("income YoY change (latest vs prior): share < -20%, -10%; pctiles p5,p10,p50","""
 with a as (select organisation_number, max(i) filter (where rn=1) i1, max(i) filter (where rn=2) i2, max(i) filter (where rn=4) i4 from hist group by 1)
 select avg((i1/i2-1<-0.2)::int), avg((i1/i2-1<-0.1)::int), quantile_cont(i1/i2-1,[0.05,0.1,0.5]), avg((i1/i4-1<-0.2)::int) from a where i2>0""")
q("expenditure growth > income growth (3yr)","""
 with a as (select organisation_number, max(i) filter (where rn=1) i1, max(i) filter (where rn=4) i4, max(e) filter (where rn=1) e1, max(e) filter (where rn=4) e4 from hist group by 1)
 select avg((e1/e4 - i1/i4 > 0.1)::int), avg((e1/e4 - i1/i4 > 0.25)::int) from a where i4>0 and e4>0""")
q("income concentration: max source share pctiles p50,p75,p90 | share>80%,>90%","""
 with a as (select greatest(income_donations_and_legacies,income_other_trading_activities,income_charitable_activities,income_investments,income_other)/nullif(income_total_income_and_endowments,0) s from pbl)
 select quantile_cont(s,[0.5,0.75,0.9]), avg((s>0.8)::int), avg((s>0.9)::int) from a""")
q("govt income share (parta latest) >75%","""select avg(((coalesce(income_from_government_contracts,0)+coalesce(income_from_government_grants,0))/nullif(total_gross_income,0)>0.75)::int), count(*)
 from 'charity_annual_return_parta.parquet' a join scope using(organisation_number) where latest_fin_period_submitted_ind""")
q("scope reporting status","select charity_reporting_status,count(*) from scope group by 1 order by 2 desc")
q("scope insolvent/admin/ any published report","select sum(charity_insolvent::int),sum(charity_in_administration::int),(select count(distinct organisation_number) from 'charity_published_report.parquet' join scope using(organisation_number)) from scope")
q("late filing history (AR21+): received after due date — share of scoped charities with >=1, >=2 late","""
 with l as (select h.organisation_number, sum((coalesce(h.date_annual_return_received, '2099-01-01') > h.reporting_due_date)::int) filter (where h.reporting_due_date < '2026-11-29') nlate, count(*) n
   from 'charity_annual_return_history.parquet' h join scope using(organisation_number) group by 1)
 select avg((nlate>=1)::int), avg((nlate>=2)::int), avg(n) from l""")
q("trustees: count pctiles; share <3; share appointed in last 12m (pctiles)","""
 with t as (select organisation_number, count(*) n, avg((trustee_date_of_appointment>=date '2026-11-29' - interval 12 month)::int) new12 from 'charity_trustee.parquet' join scope using(organisation_number) group by 1)
 select quantile_cont(n,[0.1,0.5,0.9]), avg((n<3)::int), quantile_cont(new12,[0.5,0.75,0.9,0.95]), (select count(*) from scope)-count(*) from t""")
q("region: area_of_operation Region values","select geographic_area_description,count(*) from 'charity_area_of_operation.parquet' a join scope using(organisation_number) where geographic_area_type='Region' group by 1 order by 2 desc")
q("scope: charities with >1 Region / with no region / Throughout E&W","""with r as (select organisation_number, count(*) filter (where geographic_area_type='Region') nr from 'charity_area_of_operation.parquet' join scope using(organisation_number) group by 1)
 select count(*) filter (where nr=1), count(*) filter (where nr>1), count(*) filter (where nr=0), (select count(*) from scope)-count(*) from r""")
