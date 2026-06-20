#!/usr/bin/env node
// Archived verbatim from:
// https://github.com/zamaudio/ptformat/wiki/Block-structure-in-HexView-(partial-interpretation)
// Author: Maurits Lamers, edited Jan 14, 2019
//
// Usage: first de-obfuscate a session with ptformat's ptunxor tool, then
// run this script against the result:
//   ./ptunxor "session.ptx" > session.unxor
//   node read_unxored_ptformat.js session.unxor
//
// See ../docs/01_research_findings.md and
// ../research/ptformat_wiki_block_structure.md for context and what has
// been independently confirmed against a real test session.

if (process.argv.length === 2) {
  console.log(`read_unxored_ptformat: no file to read.

  Usage:
    read_unxored_ptformat [options] filename

  Options:
    --fullhex  Always show the hex, even if the layout is declared

  `);
  process.exit(0);
}


const filename = process.argv[process.argv.length - 1];
const showFullHex = process.argv.indexOf('--fullhex') !== -1;

const fs = require('fs');
const path = require('path');

/** @type {Buffer} */
const file = fs.readFileSync(filename);
// gets buffer

// check header
console.log('bitcode', file.toString('ascii',1,17));
if (file[0] !== 0x03 || file.toString('ascii',1,17) !== "0010111100101011") {
  console.log("Not a protools file");
  return
}

const isBigEndian = !!file[17]; // 0 if LE, 1 if BE

function makeHexChar (byte) {
  let b = byte.toString(16);
  return b.length === 1 ? "0" + b : b;
}

function makeHexString (...nums) {
  var s = nums.map(makeHexChar);
  return `0x${s.join("")}`;
}

function readBlockAt (buffer, pos, parentBlock) {
  if (buffer[pos] !== 0x5a) {
    console.log('weird, an unfinished block, breaking at ', pos);
    return;
  }
  const blockType = isBigEndian ? file.readUInt16BE(pos + 1) : file.readUInt16LE(pos + 1);
  const blockSize = isBigEndian ? file.readUInt32BE(pos + 3) : file.readUInt32LE(pos + 3);
  const contentType = isBigEndian ? file.readUInt16BE(pos + 7) : file.readUInt16LE(pos + 7);
  const totalBlockSize = 1 + 2 + 4 + blockSize;

  const blockTypeString = isBigEndian ?
    makeHexString(file.readUInt8(pos + 2), file.readUInt8(pos + 1)) :
    makeHexString(file.readUInt8(pos + 1), file.readUInt8(pos + 2)) ;
  const contentTypeString = isBigEndian ?
    makeHexString(file.readUInt8(pos + 8), file.readUInt8(pos + 7)) :
    makeHexString(file.readUInt8(pos + 7), file.readUInt8(pos + 8));

  const childBlocks = [];
  const blockContent = buffer.slice(pos + 1 + 2 + 4, pos + totalBlockSize);
  const ret = {
    pos,
    blockType, blockSize, totalBlockSize,
    contentType, blockTypeString, contentTypeString,
    blockContent, childBlocks,
    parentBlock
  };
  // now we recursively dive down the block
  let contentPos = buffer.indexOf(0x5a, pos + 1 + 2 + 4);
  while (contentPos !== -1 && contentPos < pos + totalBlockSize) {
    let b = readBlockAt (buffer, contentPos, ret);
    if (b) {
      childBlocks.push(b);
      contentPos = contentPos + b.totalBlockSize;
    }
    else contentPos += 1;
    contentPos = buffer.indexOf(0x5a, contentPos);
  }
  return ret;
}





// 18 and 19 are some bytes of which is unclear what they mean
// then at 20 we get the first 5a, we split everything up in blocks from there
const blocks = [];
let i = 20;
let done = false;
do  {
  let block = readBlockAt(file, i);
  if (!block) {
    break;
  }
  blocks.push(block);
  i += block.totalBlockSize || 1; // one for marker, two for type, 4 for block size int
} while (i < file.length)


var totalBlockAmount = blocks.reduce(function r (prev, next) {
  return prev + 1 + next.childBlocks.reduce(r, 0);
}, 0);

console.log("number of top level blocks", blocks.length);
console.log('total amount of blocks', totalBlockAmount);

/*
  layout: array of objects
  layout object:
    - type: number in case number of [number] bits. signed is in the separate signed property
      if type is string: it means: a 32bit unsigned int, telling length of string, followed
      by the string of that length.
      If type is 'path', it is assumed to be a series of strings, prepended by the amount
    - signed: false true, in case of number
    - name: field name
    - omit: true or false, whether to include the field in the displayed result

*/

const contentTypes = {
  "0x0300": {
    description: "product info, including version",
    layout: [
      { type: 16, signed: false, name: 'content type', omit: true },
      { type: 8, signed: false, name: 'unknown'},
      { type: 'string', name: 'Product name' },
      { type: 32, signed: false, name: 'possible version depths?'},
      { type: 32, signed: false, name: 'Major version'},
      { type: 32, signed: false, name: 'Minor version' },
      { type: 32, signed: false, name: 'Patch version' },
      { type: 'string', name: 'Version text'},
      { type: 8, signed: false, name: 'unknown' },
      { type: 'string', name: 'Release' },
      { type: 8, signed: false, name: 'unknown' },
      { type: 'string', name: 'File type name'},
      { type: 8, signed: false, name: 'unknown' },
      { type: 8, signed: false, name: 'unknown, possibly some OS indicator, as it differs per OS' },
      { type: 'string', name: 'Operating System'},
      { type: 32, signed: false, name: 'unknown' },
      { type: 8, signed: false, name: 'unknown' },
    ]
  },
  "0x0410": {
    description: "audio content list, always block type 2",
    parser: function (block) {
      const buffer = block.blockContent;

      let numberOfSoundFiles = isBigEndian ? buffer.readUInt32BE(2) : buffer.readUInt32LE(2);
      // take the child having content type 0x3a10, as that contains the file lists
      const fileLists = block.childBlocks.find(cb => cb.contentTypeString === "0x3a10");
      // the file lists can contain both paths and files
      // 0x01 indicates a path, 0x02 indicates a file
      // probably done because of not having to save the full path for every file
      if (!fileLists) return [];
      const flbuffer = fileLists.blockContent;
      let pos = 6; // skipping the content type and counter
      let done = false;
      let currentDir = "";
      let previousType;
      let curType;
      let ret = [];
      while (pos < flbuffer.length && !done) {
        curType = flbuffer[pos];
        if (curType === 0x01) { // directory
          pos += 5; // skip counter
          const len = isBigEndian ? flbuffer.readUInt32BE(pos) : flbuffer.readUInt32LE(pos);
          const start = pos + 4;
          const end = start + len;
          if (previousType !== 0x01) {
            currentDir = flbuffer.toString('ascii', pos + 4, pos + 4 + len);
          }
          else if (previousType === 0x01) {
            currentDir += "/" + flbuffer.toString('ascii', pos + 4, pos + 4 + len);
          }
          pos = start + len + 4; // for some reason always an empty string
        }
        else if (curType === 0x02) {
          pos += 1;
          const fileType = isBigEndian ? flbuffer.readUInt32BE(pos) : flbuffer.readUInt32LE(pos);
          pos += 4;
          const len = isBigEndian ? flbuffer.readUInt32BE(pos) : flbuffer.readUInt32LE(pos);
          const start = pos + 4;
          const end = start + len;
          const filename = flbuffer.toString('ascii', start, end);
          ret.push({ path: currentDir + "/" + filename, fileType });
          pos = end + 4; // WAVE / AVEW / AIFF / FFAI
        }
        else {
          done = true;
        }
        previousType = curType;
      }
      return ret.map(r => `path: ${r.path}, fileType: ${r.fileType}`);
    }
  },
  "0x0310": {
    description: "audio file meta data",
    layout: [
      { type: 16, signed: false, name: 'content type', omit: true },
      { type: 32, signed: false, name: 'file number, most likely in the order of file names' },
    ]
  },
  "0x0110": {
    description: "meta data block, file number is in the parent block",
    layout: [
      { type: 16, signed: false, name: 'content type', omit: true },
      { type: 32, signed: false, name: 'sample rate' },
      { type: 8, signed: false, name: 'unknown, always 0x01' },
      { type: 8, signed: false, name: 'bitness' },
      { type: 64, signed: false, name: 'number of samples / frames' },
      { type: 8, signed: false, name: 'unknown, always 0x03' },
      { type: 32, signed: false, name: 'unknown (empty)' },
      { type: 32, signed: false, name: 'unknown, always 0x2a' },
      { type: 32, signed: false, name: 'unknown (format unsure)' },
      { type: 32, signed: false, name: 'unknown (format unsure)' },
    ]
  },
  "0x3a10": {
    description: "audio file list",
  },
  "0x1a27": {
    description: "only occurs in 12, contains 'Markers'",
  },
  "0x2810": {
    description: "session settings",
    layout: [
      { type: 16, signed: false, name: 'content type', omit: true },
      { type: 8, signed: false, name: 'unknown, always 0x03' },
      { type: 8, signed: false, name: 'bitness' },
      { type: 32, signed: false, name: 'sample rate'},
      { type: 8, signed: false, name: 'unknown, format unclear' },
      { type: 32, signed: false, name: 'unknown, format unclear' },
      { type: 8, signed: false, name: 'unknown, 0x01' },
      { type: 'path', name: "path to io settings file" },
      { type: 'string', name: 'io settings filename' },

    ]
  },
  "0x6720": {
    description: "session info, path of session",
    layout: [
      { type: 16, signed: false, name: 'content type', omit: true },
      { type: 32, signed: false, name: 'unknown 32bit' },
      { type: 32, signed: false, name: 'unknown 32bit, 0x2a 00 00 00' },
      { type: 16, signed: false, name: 'unknown, unclear whether size is right' },
      { type: 64, signed: false, name: 'unknown 64bit, unclear whether size is right' },
      { type: 32, signed: false, name: 'unknown 32bit, 0x0a 00 00 00' },
      { type: 'string', name: "Info1"},
      { type: 'string', name: "Info2" },
      { type: 'string', name: "Info3" },
      { type: 'string', name: "Info4" },
      { type: 'string', name: "Info5" },
      { type: 64, signed: false, name: 'unknown 64bit, always empty' },
      { type: 64, signed: false, name: 'unknown 64bit, always empty' },
      { type: 64, signed: false, name: 'unknown 64bit, always empty' },
      { type: 'path', name: "path to filename"},
      { type: 'string', name: 'filename'},
      { type: 32, signed: false, name: 'unknown 32bit, 0x00 00 00 00' },
    ]
  },
  "0x1125": {
    description: "Snaps block"
  }
}




// creates an array of field names plus values
function parseLayout (buffer, layout) {
  const ret = [];
  let pos = 0;
  let fieldValue;
  for (let field of layout) {
    switch (field.type) {
      case 8:
        fieldValue = field.signed? buffer.readInt8(pos): buffer.readUInt8(pos);
        pos += 1;
        break;
      case 16:
        if (isBigEndian) {
          fieldValue = field.signed ? buffer.readInt16BE(pos) : buffer.readUInt16BE(pos);
        }
        else {
          fieldValue = field.signed ? buffer.readInt16LE(pos) : buffer.readUInt16LE(pos);
        }
        pos += 2;
        break;
      case 32:
        if (isBigEndian) {
          fieldValue = field.signed ? buffer.readInt32BE(pos) : buffer.readUInt32BE(pos);
        }
        else {
          fieldValue = field.signed ? buffer.readInt32LE(pos) : buffer.readUInt32LE(pos);
        }
        pos += 4;
        break;
      case 64:
        if (isBigEndian) {
          fieldValue = field.signed ? buffer.readIntBE(pos, 8) : buffer.readUIntBE(pos, 8);
        }
        else {
          fieldValue = field.signed ? buffer.readIntLE(pos, 8) : buffer.readUIntLE(pos, 8);
        }
        pos += 8;
        break;
      case 'string':
        const len = isBigEndian? buffer.readUInt32BE(pos): buffer.readUInt32LE(pos);
        const start = pos + 4;
        const end = start + len;
        fieldValue = buffer.toString('ascii', pos+4, pos+4+len);
        pos = start + len;
        break;
      case 'path':
        const depth = isBigEndian ? buffer.readUInt32BE(pos) : buffer.readUInt32LE(pos);
        const p = [];
        pos += 4;
        for (let depth_i = 0; depth_i < depth; depth_i += 1) {
          const strlen = isBigEndian ? buffer.readUInt32BE(pos) : buffer.readUInt32LE(pos);
          pos += 4;
          p.push(buffer.toString('ascii', pos, pos + strlen));
          pos += strlen;
        }
        fieldValue = p.join("/");
        break;
      case 'filelist':
        const list = [];
        while (buffer[pos] === 0x02) {
          pos += 1;
          const ft = isBigEndian ? buffer.readUInt32BE(pos) : buffer.readUInt32LE(pos);
          pos += 4;
          const strlen = isBigEndian ? buffer.readUInt32BE(pos) : buffer.readUInt32LE(pos);
          list.push(buffer.toString('ascii', pos, pos + strlen) + ", filetype " + ft);
          pos += strlen;
        }
    }
    if (!field.omit) ret.push(`${field.name}: \t ${fieldValue}`);
  }
  return ret;
}



// idea is to create a nested schema
function describeBlock (block, indentLevel) {
  const contentType = contentTypes[block.contentTypeString];
  const description = contentType? contentType.description: "";
  const buffer = block.blockContent;
  let hexData = [];
  let hexString = "";
  const maxWidth = 24;
  let stringData = "";
  let byte;
  const divider = "".padStart(4, " ");

  for (let i = 0; i < buffer.length; i += 1) {
    byte = buffer.readUInt8(i);
    hexString += makeHexChar(byte) + " ";
    stringData += byte >= 32 && byte <= 126 ? String.fromCharCode(byte) : ".";
    if (i % maxWidth === maxWidth - 1) {
      hexString += divider + stringData;
      hexData.push(hexString);
      hexString = "";
      stringData = "";
    }
    if (i === buffer.length - 1) {
      hexString = hexString.padEnd(24*3, " ") + divider + stringData;
      hexData.push(hexString);
    }
  }

  if (contentType) {
    if (contentType.parser) {
      const parsed = contentType.parser(block);
      hexData = showFullHex? parsed.concat(hexData): parsed;
    }
    else if (contentType.layout) {
      if (showFullHex) {
        hexData = parseLayout(buffer, contentType.layout).concat(hexData);
      }
      else hexData = parseLayout(buffer, contentType.layout);
    }
  }

  const template = [
    `Block type ${block.blockTypeString} (${block.blockType})`,
    `Block size ${block.blockSize}`,
    `Content type ${block.contentTypeString} (${block.contentType}) ${description}`,
  ].concat(hexData);
  const indent = "".padStart(indentLevel*2, " ");
  let ret = template.map(s => indent + s);
  if (block.childBlocks) {
    block.childBlocks.forEach(cb => {
      ret = ret.concat(describeBlock(cb, indentLevel + 1));
    })
  }
  return ret.join("\n");
}

console.log('Description:');
blocks.forEach(b => {
  console.log(describeBlock(b, 0));
});
