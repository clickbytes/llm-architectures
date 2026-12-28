## 1. The question

A coding agent pays for every token it reads, and it pays again in each later request, because the
whole conversation is sent every time. Advice on code structure for agents follows from this. Put
all code of a feature in one place, and the agent reads less. Vertical slices do that. Layers spread
one feature over an endpoint, a service and a repository.

The project's hypothesis says that slices save at least 20% of the tokens per accepted local
feature. Preparation for a test at the size of a demo service, about 200 lines, showed a problem. An agent can read
all of such a service in one step, and then the design cannot matter much. The author of the project
therefore asked whether the effect belongs to large code bases, where an agent has to find its way. This paper reports
the first sessions with a real agent on that question.

> Does the saving of vertical slices over layers grow when the code base grows from about 200 to
> about 100,000 lines?

### 1.1 Decisions in force

<!-- table: decisions -->
