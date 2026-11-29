import duckdb,sys,os
os.chdir(sys.argv[1]); c=duckdb.connect()
def q(title,sql,n=40):
    print(f"\n# {title}")
    for r in c.execute(sql).fetchmany(n): print("  ", tuple(round(x,3) if isinstance(x,float) else x for x in r))
c.execute("""create view scope as select * from 'charity.parquet' where charity_registration_status='Registered' and linked_charity_number=0 and latest_income>500000""")
q("trustee rows in scope by t.linked_charity_number<>0","select t.linked_charity_number<>0, count(*) from 'charity_trustee.parquet' t join scope s using(organisation_number) group by 1")
q("region values (scope)","select geographic_area_description,count(*) from 'charity_area_of_operation.parquet' a join scope using(organisation_number) where geographic_area_type='Region' group by 1 order by 2 desc")
q("scope region count: exactly1, >1, 0(no region row), no aoo rows","""with r as (select organisation_number, count(*) filter (where geographic_area_type='Region') nr from 'charity_area_of_operation.parquet' join scope using(organisation_number) group by 1)
 select count(*) filter (where nr=1), count(*) filter (where nr>1), count(*) filter (where nr=0), (select count(*) from scope)-count(*) from r""")
q("scope postcode present","select avg((charity_contact_postcode is not null)::int) from scope")
q("removed main charities 2021-11..2026-11 whose latest_income>500k, by reason","""
 select e.reason, count(*), sum((p.organisation_number is not null)::int) has_partb from 'charity.parquet' c
 join (select organisation_number, reason from 'charity_event_history.parquet' where event_type='Removed' qualify row_number() over (partition by organisation_number order by date_of_event desc)=1) e using(organisation_number)
 left join (select distinct organisation_number from 'charity_annual_return_partb.parquet') p using(organisation_number)
 where c.charity_registration_status='Removed' and c.linked_charity_number=0 and c.latest_income>500000 and c.date_of_removal>='2021-11-29' group by 1 order by 2 desc""")
q("removed large: latest_fin_period end vs removal gap (yrs) pctiles","select quantile_cont(datediff('day',latest_acc_fin_period_end_date,date_of_removal)/365.25,[0.25,0.5,0.75]) from 'charity.parquet' where charity_registration_status='Removed' and linked_charity_number=0 and latest_income>500000 and date_of_removal>='2021-11-29'")
q("currently registered with insolvent flag: how many have income>500k / reporting status","select latest_income>500000, charity_reporting_status, count(*) from 'charity.parquet' where charity_registration_status='Registered' and linked_charity_number=0 and (charity_insolvent or charity_in_administration) group by all order by 3 desc",12)
q("AR history: received vs due date and accounts received, latest cycles in scope (share late by cycle)","""select ar_cycle_reference, count(*), avg((date_annual_return_received>reporting_due_date)::int), avg((date_annual_return_received is null and reporting_due_date<'2026-11-29')::int)
 from 'charity_annual_return_history.parquet' join scope using(organisation_number) group by 1 order by 1 desc""",8)
