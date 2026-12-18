using NUnit.Framework;
using FluentAssertions;
using System.Collections.Generic;
using System.Linq;

namespace YiSha.BusinessTest
{
    [TestFixture]
    public class UpsertSemanticsTests
    {
        private class VariableRecord
        {
            public string ContractType { get; set; }
            public string UserVarName { get; set; }
            public int StepNo { get; set; }
            public string OriginalValue { get; set; }
            public string ResolvedValue { get; set; }
        }

        private List<VariableRecord> SimulateUpsert(
            List<VariableRecord> existing,
            List<VariableRecord> incoming)
        {
            var existingLookup = existing.ToDictionary(
                e => $"{e.ContractType}_{e.UserVarName}_{e.StepNo}",
                e => e);

            var result = new List<VariableRecord>();
            var incomingKeys = new HashSet<string>();

            foreach (var inc in incoming)
            {
                var key = $"{inc.ContractType}_{inc.UserVarName}_{inc.StepNo}";
                incomingKeys.Add(key);

                if (existingLookup.TryGetValue(key, out var existingVar))
                {
                    result.Add(new VariableRecord
                    {
                        ContractType = inc.ContractType,
                        UserVarName = inc.UserVarName,
                        StepNo = inc.StepNo,
                        OriginalValue = !string.IsNullOrEmpty(inc.OriginalValue) ? inc.OriginalValue : existingVar.OriginalValue,
                        ResolvedValue = existingVar.ResolvedValue
                    });
                }
                else
                {
                    var closestMatch = existing.FirstOrDefault(e =>
                        e.ContractType == inc.ContractType &&
                        e.StepNo == inc.StepNo &&
                        !incomingKeys.Contains($"{e.ContractType}_{e.UserVarName}_{e.StepNo}"));

                    result.Add(new VariableRecord
                    {
                        ContractType = inc.ContractType,
                        UserVarName = inc.UserVarName,
                        StepNo = inc.StepNo,
                        OriginalValue = !string.IsNullOrEmpty(inc.OriginalValue) ? inc.OriginalValue : closestMatch?.OriginalValue,
                        ResolvedValue = closestMatch?.ResolvedValue
                    });
                }
            }

            return result;
        }

        [Test]
        public void SameUserVarName_ReSave_UpdatesExistingRecord()
        {
            var existing = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 1, OriginalValue = "add request", ResolvedValue = "add request" }
            };
            var incoming = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 1, OriginalValue = "add request v2", ResolvedValue = null }
            };

            var result = SimulateUpsert(existing, incoming);
            result.Should().HaveCount(1);
            result[0].OriginalValue.Should().Be("add request v2");
            result[0].ResolvedValue.Should().Be("add request");
        }

        [Test]
        public void ChangedUserVarName_MigratesOriginalValue()
        {
            var existing = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 1, OriginalValue = "add request", ResolvedValue = "add request" }
            };
            var incoming = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "button_name", StepNo = 1, OriginalValue = null, ResolvedValue = null }
            };

            var result = SimulateUpsert(existing, incoming);
            result.Should().HaveCount(1);
            result[0].UserVarName.Should().Be("button_name");
            result[0].OriginalValue.Should().Be("add request");
        }

        [Test]
        public void MultipleVariablesOnSameStep_UpdatedIndependently()
        {
            var existing = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 1, OriginalValue = "submit", ResolvedValue = "submit" },
                new VariableRecord { ContractType = "2", UserVarName = "result_text", StepNo = 1, OriginalValue = "success", ResolvedValue = "success" }
            };
            var incoming = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 1, OriginalValue = "submit v2", ResolvedValue = null },
                new VariableRecord { ContractType = "2", UserVarName = "result_text", StepNo = 1, OriginalValue = null, ResolvedValue = null }
            };

            var result = SimulateUpsert(existing, incoming);
            result.Should().HaveCount(2);
            result.First(r => r.UserVarName == "btnname").OriginalValue.Should().Be("submit v2");
            result.First(r => r.UserVarName == "result_text").OriginalValue.Should().Be("success");
        }

        [Test]
        public void OrphanedRecords_AreDeleted()
        {
            var existing = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 1, OriginalValue = "submit", ResolvedValue = "submit" },
                new VariableRecord { ContractType = "1", UserVarName = "oldvar", StepNo = 2, OriginalValue = "old", ResolvedValue = "old" }
            };
            var incoming = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 1, OriginalValue = "submit", ResolvedValue = null }
            };

            var result = SimulateUpsert(existing, incoming);
            result.Should().HaveCount(1);
            result[0].UserVarName.Should().Be("btnname");
        }

        [Test]
        public void NewVariableAdded_NoExistingMatch_CreatedFresh()
        {
            var existing = new List<VariableRecord>();
            var incoming = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 1, OriginalValue = "submit", ResolvedValue = null }
            };

            var result = SimulateUpsert(existing, incoming);
            result.Should().HaveCount(1);
            result[0].UserVarName.Should().Be("btnname");
            result[0].OriginalValue.Should().Be("submit");
            result[0].ResolvedValue.Should().BeNull();
        }

        [Test]
        public void InAndOutVariables_SameUserVarName_DifferentContractTypes()
        {
            var existing = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 1, OriginalValue = "submit", ResolvedValue = "submit" },
                new VariableRecord { ContractType = "2", UserVarName = "btnname", StepNo = 1, OriginalValue = "clicked", ResolvedValue = "clicked" }
            };
            var incoming = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 1, OriginalValue = "submit v2", ResolvedValue = null },
                new VariableRecord { ContractType = "2", UserVarName = "btnname", StepNo = 1, OriginalValue = "clicked v2", ResolvedValue = null }
            };

            var result = SimulateUpsert(existing, incoming);
            result.Should().HaveCount(2);
            result.First(r => r.ContractType == "1").OriginalValue.Should().Be("submit v2");
            result.First(r => r.ContractType == "2").OriginalValue.Should().Be("clicked v2");
        }

        [Test]
        public void StepNoChanged_TreatedAsNewRecord()
        {
            var existing = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 1, OriginalValue = "submit", ResolvedValue = "submit" }
            };
            var incoming = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 2, OriginalValue = "cancel", ResolvedValue = null }
            };

            var result = SimulateUpsert(existing, incoming);
            result.Should().HaveCount(1);
            result[0].StepNo.Should().Be(2);
            result[0].OriginalValue.Should().Be("cancel");
        }

        [Test]
        public void EmptyIncoming_ClearsAllExistingRecords()
        {
            var existing = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 1, OriginalValue = "submit", ResolvedValue = "submit" },
                new VariableRecord { ContractType = "2", UserVarName = "result", StepNo = 1, OriginalValue = "ok", ResolvedValue = "ok" }
            };
            var incoming = new List<VariableRecord>();

            var result = SimulateUpsert(existing, incoming);
            result.Should().BeEmpty();
        }

        [Test]
        public void IncomingWithNullOriginalValue_PreservesExistingOriginalValue()
        {
            var existing = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "url", StepNo = 1, OriginalValue = "https://example.com", ResolvedValue = "https://example.com" }
            };
            var incoming = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "url", StepNo = 1, OriginalValue = null, ResolvedValue = null }
            };

            var result = SimulateUpsert(existing, incoming);
            result.Should().HaveCount(1);
            result[0].OriginalValue.Should().Be("https://example.com");
        }

        [Test]
        public void MultipleSteps_EachUpdatedIndependently()
        {
            var existing = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 1, OriginalValue = "next", ResolvedValue = "next" },
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 2, OriginalValue = "submit", ResolvedValue = "submit" },
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 3, OriginalValue = "cancel", ResolvedValue = "cancel" }
            };
            var incoming = new List<VariableRecord>
            {
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 1, OriginalValue = "next v2", ResolvedValue = null },
                new VariableRecord { ContractType = "1", UserVarName = "btnname", StepNo = 3, OriginalValue = "cancel v2", ResolvedValue = null }
            };

            var result = SimulateUpsert(existing, incoming);
            result.Should().HaveCount(2);
            result.First(r => r.StepNo == 1).OriginalValue.Should().Be("next v2");
            result.First(r => r.StepNo == 3).OriginalValue.Should().Be("cancel v2");
        }
    }
}
