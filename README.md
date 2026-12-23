# Internship watcher

Checks 450 company job boards (Greenhouse, Lever, Ashby) plus five public GitHub lists (Simplify, vanshb03,
zapply, zshah101, speedyapply) about every
10 minutes and pushes new Summer 2027 software intern roles to your phone.

## Setup
1. Make a **public** GitHub repo and put these files in it, including the `.github` folder.
2. Install the free **ntfy** app and subscribe to a long random topic name, like `khoa-roles-` plus 16 random
   characters. Anyone who knows the name can read it, so never put it in the code.
3. In the repo: Settings > Secrets and variables > Actions > New repository secret. Name: `NTFY_TOPIC`. Value: your topic name.
4. Actions tab > watch > Run workflow, tick the test box. Your phone should buzz.
5. Run it again without the box. The first run only records what is already posted, so it sends nothing.

## Good to know
- Public matters: scheduled runs are free there. A private repo would burn through the free minutes.
- GitHub sometimes starts scheduled runs late or skips one, so treat 10 minutes as the goal, not a promise.
- Companies on Workday or their own sites (Google, Apple, Amazon, Nvidia, Tesla...) are only covered through the lists.
- Only roles near Irvine or San Jose alert. Orange County, Long Beach, the South Bay and Peninsula are urgent; LA, SF and
  the East Bay are high priority. Change `NEAR` and `WIDER` in `watcher.py` to move the line.
- To add a company, add its name, job board type and slug to `boards.json`. The slug is the company part of its job board
  link, like `spacex` in `job-boards.greenhouse.io/spacex`.
- If a third of the sources (or two of the lists) stop working or a push fails, the run goes red. GitHub can email you about failed runs.
- To change which titles count, edit `SOFTWARE` and `EXCLUDE` at the top of `watcher.py`.
