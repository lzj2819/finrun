package runtimeapp

import (
	"encoding/json"
	"sync"

	"finrun/internal/history"
	"finrun/internal/taskapi"
)

// Only consult this cache after ListHistory has scoped the run to its owner.
// Keep small projections of immutable publications, never raw report bytes.
type researchSummaryCache struct {
	mu    sync.Mutex
	items map[string]taskapi.ResearchSummary
}

func (c *researchSummaryCache) get(ref string) *taskapi.ResearchSummary {
	c.mu.Lock()
	defer c.mu.Unlock()
	summary, ok := c.items[ref]
	if !ok {
		return nil
	}
	return &summary
}

func (c *researchSummaryCache) put(ref string, summary taskapi.ResearchSummary) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.items == nil {
		c.items = make(map[string]taskapi.ResearchSummary)
	}
	if len(c.items) >= 512 {
		for key := range c.items {
			delete(c.items, key)
			break
		}
	}
	c.items[ref] = summary
}

func publishedSummary(raw []byte) *taskapi.ResearchSummary {
	var doc struct {
		Company struct {
			Name string `json:"name"`
		} `json:"company"`
		Reading struct {
			Latest string `json:"latest_period_end"`
		} `json:"reading"`
		Periods []struct {
			End string `json:"period_end"`
		} `json:"periods"`
		Metadata struct {
			Mode string `json:"model_mode"`
		} `json:"metadata"`
		Identity *struct {
			Company string `json:"company"`
		} `json:"identity"`
		Anchor struct {
			End string `json:"report_period"`
		} `json:"report_anchor"`
		Mode string `json:"model_mode"`
	}
	if json.Unmarshal(raw, &doc) != nil {
		return nil
	}
	s := taskapi.ResearchSummary{CompanyName: doc.Company.Name, PeriodEnd: doc.Reading.Latest, ModelMode: doc.Metadata.Mode}
	if doc.Identity != nil {
		s = taskapi.ResearchSummary{CompanyName: doc.Identity.Company, PeriodEnd: doc.Anchor.End, ModelMode: doc.Mode, Investigation: true}
	} else if s.PeriodEnd == "" {
		for _, p := range doc.Periods {
			if history.ValidDate(p.End) && p.End > s.PeriodEnd {
				s.PeriodEnd = p.End
			}
		}
	}
	if !history.ValidDate(s.PeriodEnd) {
		s.PeriodEnd = ""
	}
	if s.ModelMode != "mock" && s.ModelMode != "live" {
		s.ModelMode = ""
	}
	return &s
}
