# Demo walkthrough (about 10 minutes)

| Time | Show | Say |
|---|---|---|
| 0:00 | Home, replay of a comeback | What the project is about: 16 seasons, two leagues, one free API. The goals in the replay come straight from `fact_goal`. |
| 1:00 | Time machine table | Move the slider. The table is not downloaded, it is rebuilt from the match results. Press play in "Play the season". |
| 2:30 | Data health, "Points check" | The API table ignores points deductions. Sandhausen has 43 points there for 2015/16 and really finished with 40. |
| 3:30 | Data health, "Missing goals" | Volunteer data has gaps. They are measured and shown, and I know which answers they affect. |
| 4:30 | Title race | One line per team. Pick 2022/23 and look at the last two matchdays. |
| 6:00 | Match predictor | Swap home and away and watch the bar move. That difference is home advantage. |
| 7:00 | Home advantage lab | Compare the two leagues. The difference without fans has to be bigger than pure chance before it means something. |
| 8:00 | Model report card | Fitted on 2010 to 2018 only. Show the calibration, then the list of things that do not work. |
| 9:00 | SQL answers, question 13 or 18 | Gaps and islands for unbeaten runs, or the index proof. |
| 9:40 | Terminal or Actions tab | One command rebuilds everything, running it twice adds no duplicates. |

Questions that may come up:

- **Why not tune on newer seasons?** Then there would be no honest test left.
- **Why are Elo and Poisson almost equal?** Both use the same rating gap. The goal model only adds the scorelines.
- **Why shift the ratings every summer?** Weak teams leave and average ones come in, so the average would climb each year. The shift is the same for all teams that stay, so predictions do not change.
- **What would you add next?** Squad values or line-ups, a lower starting rating for promoted teams, and ratings that move during the simulation.
