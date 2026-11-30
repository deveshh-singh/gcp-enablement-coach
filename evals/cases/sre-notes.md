notes from the SRE book club, week 3 - error budgets

- an SLO is a target for a service level indicator (SLI) over a window. e.g. 99.5% of
  quiz requests succeed, measured over 28 days
- the error budget is what's left: 100% - SLO. at 99.5% over 28 days that's about 3.4
  hours of failure, or 0.5% of requests
- 100% is the wrong target. users can't tell 99.99 from 100 because their own wifi
  fails more often, and chasing it stops all releases
- if the budget is spent, policy says freeze feature releases and work on reliability
  until it recovers. if there's budget left, it's fine to take risks and ship faster
- burn rate = how fast the budget is being used compared to the even pace. burn rate 1
  uses it exactly over the window. burn rate 14.4 for 1 hour uses 2% of a 30 day budget
- alert on burn rate, not on single errors. use two windows (e.g. 1h and 5m) so the
  alert fires fast for big outages but clears quickly once fixed
- SLIs should measure what users feel: availability and latency at the load balancer,
  not CPU on one machine
- toil = manual, repetitive, automatable work that scales with the service. the book
  says keep it under 50% of an SRE's time
