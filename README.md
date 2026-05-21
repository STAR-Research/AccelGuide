
# AccelGuide - Performance Analysis Tool

  

`accelguide.py` is a comprehensive performance analysis tool that profiles application call chains and categorizes functions to identify optimization opportunities. It uses Linux `perf` to collect branch trace data and generates detailed visualizations to help understand where cycles are being spent.  

## Replicating Results (Summary)
To replicate AccelGuide's characterization results, install all necessary prerequisites (see below & `apps/README.md`), download [our traces](https://drive.google.com/drive/folders/1vF0PZPTsPYryq89RqGEemIZ9jF3nS55b?usp=sharing) into the `data` directory, and run the following commands:
```bash
cd apps
./build_all.sh
./profile_servers.sh
cd ..
sudo chown -R <username> data
python3 accelguide.py --mode=analyse --programs redis mica memcached --batch
```


## Features

-  **Function Categorization**: Automatically categorizes functions into acceleration domains:
    - Memory operations
    - Compression
    - Serialization
    - Encryption
    - RPC
    - Synchronization
    - C Libraries
    - Kernel
    - Application Logic
-  **Multiple Analysis Types**:
    - Chain CDF: Distribution of cycles across call chains
    - Hops CDF: Back-and-forth transitions between categories
    - Tax Breakdown: Starting function categories
    - Heatmaps: Transitions between category pairs
    - Chain Pattern Cycles: Acceleration opportunities (stacked bar charts with hierarchical program view)
-  **Batch Analysis**: Compare multiple programs side-by-side
-  **Customizable Granularity**:
    - Function-level analysis
    - Dynamic Basic Block (DBB) level analysis

## Installation

### Requirements

- Linux with `perf` tools installed
- Python 3.x with dependencies:
```bash
pip install matplotlib seaborn numpy
```


## Usage

### Data Collection

```bash
python  accelguide.py  --mode  collect  --pid <PID> --programName <NAME> --granularity  function
```

Arguments:

-  `--pid`: Process ID to profile
-  `--programName`: Name for the program (used in output filenames)
-  `--granularity`: `function` (default) or `dbb`
-  `--record-interval`: Recording duration in seconds (default: 10)

### Operation Classification
AccelGuide ships with a default set of categorizations. To analyze new applications, one would need to extend these as follows:

1. Create a `bucketization/` directory with keyword files for categorization:

```
bucketization/
├── mem_keywords
├── compress_keywords
├── serialization_keywords
├── encryption_keywords
├── rpc_keywords
├── sync_keywords
├── c_libraries_keywords
├── kernel_keywords
└── application_logic_keywords
```

2. Each keyword file should contain function names or patterns (one per line) that identify functions in that category. Lines starting with `#` are comments.
3. To incrementally check how many functions have been categorized, run AccelGuide with:
```
python3 accelguide.py --mode categorize --programName redis
```
This command will produce a file called `uncategorized` in the root AccelGuide directory showing which functions are yet to be provided a category. Users can use the `uncategorized` file to assist with populating the category files. It also produces a report showing which category each function is categorized to, along with a summary:
```
================================================================================
Summary by Category:
================================================================================
  Application Logic      624 functions
  C Libraries            558 functions
  Compress               182 functions
  Kernel                 137 functions
  Memory                 189 functions
  RPC                   2474 functions
  Serialization          355 functions
  Synchronization        236 functions
================================================================================
```


### Single Program Analysis

#### Collect Performance Data
  

#### Analyze Existing Data

```bash
python  accelguide.py  --mode  analyse  --programName <NAME>
```
This generates all analysis visualizations in the `results/` directory. Requires that the processed perf data file is present in the `data/` directory (e.g., `data/redis_function`)

### Batch Analysis (Multiple Programs)

#### Collect data for multiple programs:
```bash
python  accelguide.py  --mode  collect  --pid <PID1> --programName <NAME1> --granularity  function
python  accelguide.py  --mode  collect  --pid <PID2> --programName <NAME2> --granularity  function
```

#### Analyze all programs together:

```bash
python  accelguide.py  --mode  analyse  --batch  --programs <NAME1> <NAME2> ...
```

## Output Files

All visualizations are saved in the `results/` directory: 

### Single Program Mode

-  `{programName}_chain_cdf.png` - Chain cycle distribution
-  `{programName}_hops_cdf_pairs.png` - Back-and-forth hop patterns
-  `{programName}_chain_pattern_cycles.png` - Chained acceleration opportunities (stacked bar chart)
-  `{programName}_tax_bars.png` - Starting function categories
-  `{programName}_tax_heatmap.png` - Category transition patterns

  

### Batch Mode

-  `batch_chain_cdf.png` - Side-by-side chain CDFs
-  `batch_hops_cdf_pairs.png` - Side-by-side hop patterns
-  `batch_chain_pattern_cycles.png` - Hierarchical acceleration opportunities
-  `batch_tax_bars.png` - Stacked starting category comparison
-  `batch_tax_heatmap.png` - Side-by-side transition patterns

  

## Understanding the Visualizations

### Chain Pattern Cycles

-  **X-axis**: Percentage of total cycles
-  **Y-axis**: Chain types (combinations of acceleration categories)
-  **Hierarchical view**: Programs grouped with their chain types
-  **Colored segments**: Different acceleration categories
-  **Labels**: Percentage labels (≥3%) show cycle consumption
-  **Dividing lines**: Separate program groups
**What it shows**: Which combinations of acceleration-domain functions consume the most cycles, organized by program. Use this to identify which operations would benefit most from optimization.

### Tax Heatmap

-  **Rows/Columns**: Acceleration categories
-  **Cell values**: Average number of function calls between categories
-  **Annotation**: Count of chains with paths between categories

  **What it shows**: How often functions transition between categories, revealing dependencies and coupling.


### Tax Breakdown

-  **X-axis**: Acceleration categories
-  **Y-axis**: Percent of samples
-  **Bars**: Starting function category distribution

**What it shows**: Which operations typically start execution - useful for understanding entry points.

### Chain CDF
-  **X-axis**: Percent of chains
-  **Y-axis**: Percent of cycles

**What it shows**: Whether execution is distributed (curved) or concentrated (steep). Steep curves indicate a few chains consume most cycles.

### Hops CDF
-  **X-axis**: Number of back-and-forth executions
-  **Y-axis**:  Percent of chains

**What it shows**: How much interleaving happens between categories - high hop counts indicate significant data movement overheads.

## Troubleshooting

### "No pattern_cycles to plot"

- Recording interval was too short or process wasn't active
- Try collecting with longer `--record-interval`

### Missing categories in visualizations

- Check that `bucketization/` directory exists with all keyword files
- Verify keyword files have correct function names

### Permission denied when running perf

- May need `sudo` or proper perf permissions
- Check: `cat /proc/sys/kernel/perf_event_paranoid`