using System.Collections.Generic;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    /// <summary>
    /// Ontology DTOs — Phase P1-E (harness-semantic-layer-solidification spec).
    /// Shared between OntologyController (WebApi) and OntologyBLL (Business).
    /// </summary>

    /// <summary>POST /api/ontology/save request body</summary>
    public class OntologySaveRequest
    {
        /// <summary>Project identifier (e.g., oneforma, flow, testing_coworker)</summary>
        public string Project { get; set; }

        /// <summary>Ontology JSON (entity_hierarchy / test_data_naming / core_flows)</summary>
        public Dictionary<string, object> Ontology { get; set; }
    }

    /// <summary>POST /api/ontology/upload response</summary>
    public class OntologyUploadResult
    {
        /// <summary>Absolute path to the directory where uploaded documents were saved</summary>
        public string DocumentsDir { get; set; }

        /// <summary>Number of files saved</summary>
        public int FileCount { get; set; }

        /// <summary>List of saved file names</summary>
        public List<string> SavedFiles { get; set; } = new List<string>();
    }
}
